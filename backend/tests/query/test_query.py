from contextlib import contextmanager
from secrets import token_hex

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.query import guard, repository, service
from tests.report.conftest import login, make_staff

RUN = '/api/v1/query/run'


@pytest.fixture(autouse=True)
def schema(db_engine):
    with db_engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE nl2sql_audit (user_id INTEGER, question TEXT, generated_sql TEXT, '
                             'row_count INTEGER, duration_ms INTEGER, status TEXT, error_message TEXT)')
        conn.exec_driver_sql('CREATE TABLE crm_lead (id INTEGER, owner_employee_id INTEGER, status TEXT, create_time DATE)')
        conn.exec_driver_sql('CREATE TABLE course_project (id INTEGER, project_name TEXT, category TEXT, '
                             'price NUMERIC, duration TEXT, status INTEGER)')


def test_template_scope_and_params(client, db, employee):
    other = make_staff(db)
    for who in (employee.id, other.id):
        db.execute(text("INSERT INTO crm_lead VALUES (:id,:id,'new','2026-11-01')"), {'id':who})
    db.commit()
    headers = login(client, employee)
    params = {'date_from':'2026-11-01','date_to':'2026-11-30'}
    def call(params):
        return client.post(RUN, headers=headers,json={'query_key':'lead_funnel','params':params})
    result = call(params).json()
    assert result['rows'] == [['new', 1]] and result['generated_sql'] is None and not result['nl2sql_used']
    assert call(dict(params, uid=other.id)).status_code == 400
    assert call(dict(params, date_from="not-a-date'")).status_code == 400
    assert client.post(RUN, headers=headers, json={'query_key':'psych_risk'}).status_code == 403
    keys = client.get('/api/v1/query/templates', headers=headers).json()
    assert len(keys) == 4 and 'psych_risk' not in [row['query_key'] for row in keys]


def test_employee_question_denied_and_audited(client, employee, db):
    headers = login(client, employee)
    denied = client.post(RUN, headers=headers,json={'question':'客户数量'})
    assert denied.status_code == 403 and denied.json()['code'] == 'NL2SQL_FORBIDDEN'
    assert 'rejected' in db.scalar(text('select error_message from nl2sql_audit'))
    assert client.post(RUN, headers=headers, json={'query_key':'course_catalog','question':'课程'}).status_code == 400


def test_dify_unavailable(client, admin, db, monkeypatch):
    monkeypatch.setenv('DIFY_APP_KEY_QUERY','')
    get_settings.cache_clear()
    response = client.post(RUN,headers=login(client,admin),json={'question':'课程数'})
    assert response.status_code == 503 and 'GENERATION_UNAVAILABLE' in db.scalar(text('select error_message from nl2sql_audit'))


def test_workflow_result_limited_and_audited(client, admin, db, db_engine, monkeypatch):
    db.execute(text('INSERT INTO course_project (id) VALUES (:id)'), [{'id':i} for i in range(220)])
    db.commit()
    monkeypatch.setenv('DIFY_BASE_URL','http://dify.test')
    monkeypatch.setenv('DIFY_APP_KEY_QUERY', token_hex(24))
    get_settings.cache_clear()
    raw = 'SELECT id FROM course_project ORDER BY id'
    def post(url, **kwargs):
        assert url.endswith('/v1/workflows/run') and 'crm_lead' in kwargs['json']['inputs']['schema']
        return httpx.Response(200, request=httpx.Request('POST',url),json={'data':{'status':'succeeded',
                              'outputs':{'sql': '{"sql":"'+raw+'"}', 'tables':'course_project'}}})
    monkeypatch.setattr(httpx,'post',post)
    def execute(sql):
        with db_engine.connect() as conn:
            return repository.result(conn.exec_driver_sql(sql))
    monkeypatch.setattr(repository,'run_readonly',execute)
    r = client.post(RUN,headers=login(client,admin),json={'question':'课程编号'}).json()
    assert r['row_count']==200 and r['rows'][-1]==[199] and r['columns']==['id']
    assert r['nl2sql_used'] and r['generated_sql'].endswith('LIMIT 200')
    audit = db.execute(text('SELECT question, generated_sql, status, row_count FROM nl2sql_audit')).one()
    assert tuple(audit)==('课程编号',raw,'success',200)


def test_guard_rejection_keeps_original_sql(client, db, admin, monkeypatch):
    raw = 'SELECT id FROM sys_user'
    monkeypatch.setattr(service,'generate',lambda *args, **kwargs: raw)
    r = client.post(RUN,headers=login(client,admin),json={'question':'查询'})
    assert r.status_code==403
    sql, error = db.execute(text('SELECT generated_sql, error_message FROM nl2sql_audit')).one()
    assert sql==raw and 'rejected' in error and 'sys_user' in error


def test_generation_repairs_once_after_guard_rejection(monkeypatch):
    calls = []

    def repair(question, uid, **kwargs):
        calls.append((question, uid, kwargs))
        return 'SELECT id FROM crm_lead'

    monkeypatch.setattr(service, 'generate', repair)
    sql, tree = service.validated_sql('客户编号', 7, 'SELECT id FROM sys_user')
    assert sql == 'SELECT id FROM crm_lead'
    assert tree.sql(dialect='mysql').endswith('LIMIT 200')
    assert calls == [('客户编号', 7, {
        'previous_sql': 'SELECT id FROM sys_user',
        'validation_error': '查询涉及未开放的表：sys_user',
    })]


def test_generation_must_stay_within_selected_tables(monkeypatch):
    def repair(question, uid, **kwargs):
        return {'sql': 'SELECT id FROM course_project', 'tables': frozenset({'course_project'})}

    monkeypatch.setattr(service, 'generate', repair)
    sql, tree = service.validated_sql(
        '客户编号',
        7,
        {'sql': 'SELECT id FROM crm_lead', 'tables': frozenset({'course_project'})},
    )
    assert sql == 'SELECT id FROM course_project'
    assert tree.sql(dialect='mysql').startswith('SELECT id FROM course_project')


def test_guard_rejects_internal_columns_but_allows_output_aliases():
    with pytest.raises(AppError, match='contact_hash'):
        guard.validate('SELECT contact_hash FROM event_registration')
    with pytest.raises(AppError, match='SELECT \\*'):
        guard.validate('SELECT * FROM crm_lead')
    tree = guard.validate('SELECT COUNT(*) AS lead_count FROM crm_lead ORDER BY lead_count')
    assert tree.args['limit'].expression.this == '200'


def test_manager_scope_is_injected_by_server():
    tree = guard.validate('SELECT customer_name FROM crm_lead')
    rendered = guard.executable(tree, [11, 12])
    assert '`owner_employee_id` IN (11, 12)' in rendered
    assert 'customer_name' in rendered


def test_timeout_returns_504(client, db, admin, monkeypatch):
    monkeypatch.setenv('NL2SQL_DSN','mysql+pymysql://reader@mysql/edu')
    monkeypatch.setenv('DB_DSN','mysql+pymysql://writer@mysql/edu')
    get_settings.cache_clear()
    monkeypatch.setattr(service,'generate',lambda *args:'SELECT id FROM crm_lead')
    class Engine:
        @contextmanager
        def connect(self):
            yield self
        def exec_driver_sql(self, statement):
            if statement=='SHOW GRANTS':
                return self
            if statement.startswith('SELECT'):
                raise OperationalError(None,None,Exception(3024,'timeout'))
        def scalars(self):
            return ['GRANT USAGE ON *.* TO user']
        def execution_options(self, **options):
            return self
    monkeypatch.setattr(repository,'readonly_engine',lambda dsn: Engine())
    r=client.post(RUN,headers=login(client,admin),json={'question':'日报数量'})
    assert r.status_code==504 and r.json()['code']=='QUERY_TIMEOUT'
    assert 'QUERY_TIMEOUT' in db.scalar(text('select error_message from nl2sql_audit'))


def test_internal_identity(client, employee, student, monkeypatch):
    key=token_hex(24)
    monkeypatch.setenv('AI_SERVICE_TOKEN',key)
    get_settings.cache_clear()
    path='/api/v1/internal/ai/query/run'
    body={'query_key':'course_catalog'}
    assert client.post(path,json=body,headers={'X-Acting-User-Id':str(employee.id)}).status_code==401
    headers={'X-Service-Token':key,'X-Acting-User-Id':str(student.id)}
    assert client.post(path,json=body,headers=headers).status_code==403
    headers['X-Acting-User-Id']=str(employee.id)
    assert client.post(path,json=body,headers=headers).status_code==200


def test_missing_reader_never_uses_writer(client, admin, db, monkeypatch):
    monkeypatch.setenv('NL2SQL_DSN', '')
    get_settings.cache_clear()
    monkeypatch.setattr(service, 'generate', lambda *args: 'SELECT id FROM crm_lead')
    r = client.post(RUN, headers=login(client, admin), json={'question':'查询'})
    assert r.status_code == 503 and r.json()['code'] == 'QUERY_UNAVAILABLE'
    assert db.scalar(text('select status from nl2sql_audit')) == 'failed'
