from datetime import datetime, timedelta, timezone

from app.core.errors import AppError
from app.modules.auth import repository as accounts
from app.modules.auth.service import identity
from app.modules.file.service import accessible
from app.modules.lead import service as lead_service
from app.modules.profile import extraction, repository, rules
from app.modules.profile.schemas import Profile, ProfilePage

SHANGHAI = timezone(timedelta(hours=8))
STAFF = ("admin", "manager", "employee", "team_leader")


def acting_user(db, user_id):
    row = accounts.by_id(db, user_id)
    if not row or row['status'] != 'normal':
        raise AppError("FORBIDDEN", 403, "无效的研判操作人")
    user = identity(row)
    if user.role_code not in STAFF:
        raise AppError("FORBIDDEN", 403, "研判仅限员工")
    return user


def output(row):
    values = dict(row)
    snapshot = values.pop('parse_result') or {}
    if isinstance(snapshot, dict):
        for key in (
            "matched_rules",
            "rule_score",
            "llm_score",
            "llm_confidence",
            "decision_source",
            "requires_human_review",
            "evidence",
            "risks",
            "candidates",
        ):
            if key in snapshot:
                values[key] = snapshot[key]
    if values['create_time'] is not None:
        values['create_time'] = values['create_time'].replace(tzinfo=SHANGHAI)
    return Profile.model_validate(values)


def detail(db, user, profile_id):
    row = repository.one(db, user, profile_id)
    if row is None:
        if repository.exists(db, profile_id):
            raise AppError("FORBIDDEN", 403, "无权访问该研判")
        raise AppError("NOT_FOUND", 404, "研判不存在")
    return output(row)


def detail_for_lead(db, user, lead_id):
    profile_id = lead_service.profile_id_for_lead(db, user, lead_id)
    if profile_id is None:
        raise AppError("NOT_FOUND", 404, "该线索还没有研判")
    row = repository.one_for_lead(db, profile_id)
    if row is None:
        raise AppError("NOT_FOUND", 404, "研判不存在")
    return output(row)


def listing(db, user, result, product, page, size):
    total, rows = repository.page(db, user, result, product, page, size)
    return ProfilePage(page=page, page_size=size, total=total, items=[output(row) for row in rows])


def product_options(rules):
    return [
        {
            "product_line": rule["product_line"],
            "allowed_programs": rule["rule_content"].get("allowed_programs", []),
        }
        for rule in rules
    ]


def existing_judgment(user_id, fields, options):
    try:
        return extraction.judge(user_id, fields, options)
    except AppError:
        return []


def evaluate(db, user, *, product_line, raw=None, file_id=None, extracted=None, lead_id=None):
    if lead_id is not None:
        lead_service.profiling_target(db, user, lead_id)
    path = None
    origin = {"operator_id": user.id, "source_type": "text"}
    if file_id is not None:
        row, path = accessible(db, user, file_id)
        kinds = {".xlsx": "excel", ".docx": "import", ".pdf": "pdf_resume"}
        if path.suffix not in kinds:
            raise AppError("INVALID_REQUEST", 422, "研判只支持文本、工作簿、PDF 或 Word 文档")
        origin.update(source_type=kinds[path.suffix], file_url=f"/api/v1/files/{row['file_key']}",
                      file_name=row['original_name'])
    else:
        if not raw or not raw.strip() or len(raw.encode('utf-8')) > 65535:
            raise AppError("INVALID_REQUEST", 400, "请输入可保存的研判文本")
        origin['raw_content'] = raw
    source_id = repository.start(db, origin)
    try:
        active_rules = repository.active_rules(db, product_line)
        options = product_options(active_rules)
        if extracted is not None:
            fields = extraction.fields(extracted)
            judgments = existing_judgment(user.id, fields, options)
        elif path is None:
            analysis = extraction.workflow(user.id, text=raw, product_options=options)
            fields = analysis["fields"]
            judgments = analysis["judgments"]
        elif path.suffix == '.xlsx':
            analysis = extraction.spreadsheet(path, user.id, options)
            fields = analysis["fields"]
            judgments = analysis["judgments"]
            if not judgments:
                judgments = existing_judgment(user.id, fields, options)
        else:
            analysis = extraction.workflow(
                user.id, document=path, product_options=options
            )
            fields = analysis["fields"]
            judgments = analysis["judgments"]
        judgment = rules.hybrid(fields, active_rules, judgments)
        profile_id = repository.complete(db, source_id, fields, judgment, user.id,
                                         datetime.now(SHANGHAI).replace(tzinfo=None, microsecond=0))
    except AppError as exc:
        repository.failed(db, source_id, exc.message)
        raise
    except ValueError as exc:
        repository.failed(db, source_id, "抽取字段或研判规则格式无效")
        raise AppError("INVALID_REQUEST", 422, "抽取字段或研判规则格式无效") from exc
    except Exception:
        repository.failed(db, source_id, "研判未能完成")
        raise
    if lead_id is not None:
        lead_service.attach_profile(db, user, lead_id, profile_id, {
            "gender": _gender_field(fields),
            "age": _age_field(fields),
            "education_level": _text_field(fields, "education_level", 64),
            "intended_country": _text_field(fields, "intended_country", 128),
            "intended_major": _text_field(fields, "intended_major", 128),
        })
    return detail(db, user, profile_id)


def _text_field(background: dict, key: str, limit: int) -> str | None:
    value = background.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] or None


def _gender_field(background: dict) -> str | None:
    value = str(background.get("gender") or "").strip().lower()
    if value in ("男", "m", "male"):
        return "M"
    if value in ("女", "f", "female"):
        return "F"
    return None


def _age_field(background: dict) -> int | None:
    try:
        age = int(background.get("age"))
    except (TypeError, ValueError):
        return None
    return age if 0 <= age <= 255 else None
