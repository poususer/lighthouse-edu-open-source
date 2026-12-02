import json
import re
from time import monotonic

import httpx

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.query import guard, repository, templates
from app.modules.query.schemas import QueryResult


def unfence(value):
    match = re.fullmatch(r'```(?:sql|json)?\s*\n(.*?)\n?```', value.strip(), re.I | re.S)
    return match[1].strip() if match else value.strip()


def generate(question, uid, *, previous_sql=None, validation_error=None):
    settings = get_settings()
    failure = AppError('GENERATION_UNAVAILABLE', 503, 'SQL 生成工作流不可用或输出无效')
    if not settings.dify_base_url or not settings.dify_app_key_query:
        raise failure
    url = settings.dify_base_url.rstrip('/')
    if not url.endswith('/v1'):
        url += '/v1'
    schema = {table: list(guard.TABLE_SCHEMA[table]) for table in sorted(guard.TABLES)}
    inputs = {'question': question, 'schema': json.dumps(schema, ensure_ascii=False)}
    if previous_sql is not None:
        inputs['previous_sql'] = previous_sql
    if validation_error is not None:
        inputs['validation_error'] = validation_error
    try:
        response = httpx.post(url+'/workflows/run', timeout=45,
            headers={'Authorization': 'Bearer ' + settings.dify_app_key_query},
            json={'inputs': inputs, 'response_mode': 'blocking', 'user': str(uid)})
        data = response.raise_for_status().json()['data']
        if data['status'] != 'succeeded':
            raise failure
        outputs = data['outputs']
        value = outputs['sql']
        if isinstance(value, str) and unfence(value).startswith('{'):
            value = json.loads(unfence(value))
        if isinstance(value, dict):
            value = value['sql']
        if not isinstance(value, str) or not value.strip():
            explanation = outputs.get('explanation')
            if not isinstance(explanation, str) or not explanation.strip():
                raise failure
            raise AppError('QUERY_REJECTED', 403, explanation.strip()[:500])
        tables = outputs.get('tables')
        if not isinstance(tables, str):
            raise failure
        allowed = frozenset(tables.split(','))
        if not allowed or not allowed <= guard.TABLES:
            raise failure
        return {'sql': value, 'tables': allowed}
    except (httpx.HTTPError, TypeError, KeyError, ValueError):
        raise failure from None


def _validated_generation(generation):
    if isinstance(generation, dict):
        sql = generation.get('sql')
        allowed = generation.get('tables')
    else:
        # Existing callers and tests may provide a SQL string directly.
        sql, allowed = generation, None
    if not isinstance(sql, str):
        raise AppError('GENERATION_UNAVAILABLE', 503, 'SQL 生成工作流不可用或输出无效')
    tree = guard.validate(unfence(sql), allowed)
    return sql, tree


def validated_sql(question, uid, generation):
    try:
        return _validated_generation(generation)
    except AppError as exc:
        if exc.code != 'QUERY_REJECTED':
            raise
        sql = generation.get('sql') if isinstance(generation, dict) else generation
        repaired = generate(question, uid, previous_sql=sql, validation_error=exc.message)
        return _validated_generation(repaired)


def execute(db, user, body):
    start = monotonic()
    sql = rendered = None
    def elapsed():
        return int((monotonic() - start) * 1000)

    question = body.question
    try:
        if (body.query_key is None) == (question is None):
            raise AppError('AMBIGUOUS_REQUEST', 400, '请提供模板名称或自然语言问题其中一项')
        if question is None:
            entry = templates.TEMPLATES.get(body.query_key)
            if entry is None:
                raise AppError('NOT_FOUND', 404, '查询模板不存在')
            if not templates.available(body.query_key, user):
                raise AppError('FORBIDDEN', 403, '当前角色不能使用该模板')
            schema, statement = entry
            columns, rows = repository.run_template(db, statement, templates.bindings(schema, body.params, user))
        else:
            if user.role_code not in ('admin', 'manager'):
                raise AppError('NL2SQL_FORBIDDEN', 403, '请改用业务查询模板')
            if not question.strip() or body.params:
                raise AppError('INVALID_REQUEST', 400, '自然语言问题不能为空，也不接受模板参数')
            generation = generate(question, user.id)
            sql = generation.get('sql') if isinstance(generation, dict) else generation
            sql, tree = validated_sql(question, user.id, generation)
            ids = repository.team_ids(db, user) if user.role_code == 'manager' else None
            rendered = guard.executable(tree, ids)
            columns, rows = repository.run_readonly(rendered)
    except AppError as exc:
        if question is not None:
            kind = 'rejected' if exc.http_status < 500 else 'failed'
            repository.audit(db, uid=user.id, question=question, sql=sql, count=0, duration=elapsed(),
                             status='failed', error=f'{kind}: {exc.code} — {exc.message}')
        raise
    except Exception:
        if question is not None:
            db.rollback()
            repository.audit(db, uid=user.id, question=question, sql=sql, count=0, duration=elapsed(),
                             status='failed', error='failed: 查询处理异常')
        raise
    if question is not None:
        repository.audit(db, uid=user.id, question=question, sql=sql, count=len(rows), duration=elapsed(),
                         status='success', error=None)
    return QueryResult(query_key=body.query_key, columns=columns, rows=rows, row_count=len(rows),
                       generated_sql=rendered, duration_ms=elapsed(), nl2sql_used=question is not None)
