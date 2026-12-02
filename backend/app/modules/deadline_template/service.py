"""学业节点模板：增删改查、AI 抽取预览、套用到学生个人节点。"""

from datetime import date, datetime

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.academic import repository as academic_repository
from app.modules.academic import service as academic_service
from app.modules.academic.schemas import DeadlineType
from app.modules.auth.schemas import CurrentUser
from app.modules.deadline_template import extraction, repository
from app.modules.deadline_template.schemas import (
    DeadlineTemplate,
    DeadlineTemplateApplyRequest,
    DeadlineTemplateApplyResult,
    DeadlineTemplateApplyStudent,
    DeadlineTemplateCreateRequest,
    DeadlineTemplateExtractResult,
    DeadlineTemplateItem,
    DeadlineTemplateList,
    DeadlineTemplateUpdateRequest,
)
from app.modules.file import service as file_service

_STAFF_ROLES = {"admin", "manager", "team_leader", "employee"}
_DEADLINE_TYPES = {"paper", "exam", "application", "visa", "other"}
_MAX_ITEMS = 50


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _forbidden(message: str = "无权修改该模板") -> AppError:
    return AppError("FORBIDDEN", 403, message)


def _require_staff(user: CurrentUser) -> None:
    if user.role_code not in _STAFF_ROLES:
        raise _forbidden("该操作仅限员工")


def _require_editor(user: CurrentUser, row) -> None:
    if user.role_code != "admin" and row["creator_id"] != user.id:
        raise _forbidden()


def _get_active(db: Session, template_id: int):
    row = repository.get_template(db, template_id)
    if row is None:
        raise AppError("NOT_FOUND", 404, "节点模板不存在")
    return row


def _normalize_days(value) -> list[int]:
    if not isinstance(value, list):
        return [7, 3, 1]
    days: set[int] = set()
    for item in value:
        try:
            day = int(item)
        except (TypeError, ValueError):
            continue
        if 1 <= day <= 365:
            days.add(day)
    return sorted(days, reverse=True) or [7, 3, 1]


def _item_out(row) -> DeadlineTemplateItem:
    return DeadlineTemplateItem(
        id=row["id"],
        title=row["title"],
        deadline_type=row["deadline_type"],
        description=row["description"],
        offset_days=row["offset_days"],
        reminder_enabled=bool(row["reminder_enabled"]),
        reminder_days=_normalize_days(row["reminder_days"]),
        sort_order=row["sort_order"],
    )


def _out(db: Session, row) -> DeadlineTemplate:
    return DeadlineTemplate(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        school=row["school"],
        country=row["country"],
        source_file_id=row["source_file_id"],
        creator_id=row["creator_id"],
        status=row["status"],
        create_time=row["create_time"],
        update_time=row["update_time"],
        items=[_item_out(item) for item in repository.items_for(db, row["id"])],
    )


def _field(item, name: str):
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def _clean_items(items) -> list[dict]:
    if not items:
        raise AppError("INVALID_REQUEST", 400, "模板至少需要一个条目")
    if len(items) > _MAX_ITEMS:
        raise AppError("INVALID_REQUEST", 400, "模板条目不超过 50 条")
    result = []
    for item in items:
        title = (_field(item, "title") or "").strip()
        if not title:
            raise AppError("INVALID_REQUEST", 400, "节点名称不能为空")
        deadline_type = _field(item, "deadline_type") or "other"
        if deadline_type not in _DEADLINE_TYPES:
            deadline_type = "other"
        try:
            offset_days = int(_field(item, "offset_days") or 0)
        except (TypeError, ValueError):
            raise AppError("INVALID_REQUEST", 400, "相对天数必须是整数") from None
        if not -3650 <= offset_days <= 3650:
            raise AppError("INVALID_REQUEST", 400, "相对天数需在 -3650 到 3650 之间")
        result.append({
            "title": title,
            "deadline_type": deadline_type,
            "description": (_field(item, "description") or "").strip() or None,
            "offset_days": offset_days,
            "reminder_enabled": bool(_field(item, "reminder_enabled")),
            "reminder_days": _normalize_days(_field(item, "reminder_days")),
        })
    return result


def list_templates(db: Session, user: CurrentUser) -> DeadlineTemplateList:
    _require_staff(user)
    return DeadlineTemplateList(
        items=[_out(db, row) for row in repository.list_templates(db)]
    )


def get_template(db: Session, user: CurrentUser, template_id: int) -> DeadlineTemplate:
    _require_staff(user)
    return _out(db, _get_active(db, template_id))


def create_template(
    db: Session,
    user: CurrentUser,
    body: DeadlineTemplateCreateRequest,
) -> DeadlineTemplate:
    _require_staff(user)
    items = _clean_items(body.items)
    name = body.name.strip()
    if not name:
        raise AppError("INVALID_REQUEST", 400, "模板名称不能为空")
    now = _now()
    template_id = repository.insert_template(db, {
        "name": name,
        "description": (body.description or "").strip() or None,
        "school": (body.school or "").strip() or None,
        "country": (body.country or "").strip() or None,
        "source_file_id": None,
        "ai_raw_output": None,
        "creator_id": user.id,
        "status": "active",
        "create_time": now,
        "update_time": now,
    })
    repository.replace_items(db, template_id, items)
    db.commit()
    return _out(db, _get_active(db, template_id))


def update_template(
    db: Session,
    user: CurrentUser,
    template_id: int,
    body: DeadlineTemplateUpdateRequest,
) -> DeadlineTemplate:
    _require_staff(user)
    row = _get_active(db, template_id)
    _require_editor(user, row)

    values = body.model_dump(exclude_unset=True)
    items = values.pop("items", None)
    updates: dict = {}
    for field in ("name", "description", "school", "country"):
        if field not in values:
            continue
        value = values[field]
        if field == "name":
            if not isinstance(value, str) or not value.strip():
                raise AppError("INVALID_REQUEST", 400, "模板名称不能为空")
            updates["name"] = value.strip()
        else:
            updates[field] = (value.strip() or None) if isinstance(value, str) else None

    clean_items = _clean_items(items) if items is not None else None
    if not updates and clean_items is None:
        return _out(db, row)

    updates["update_time"] = _now()
    repository.update_template(db, template_id, updates)
    if clean_items is not None:
        repository.replace_items(db, template_id, clean_items)
    db.commit()
    return _out(db, _get_active(db, template_id))


def delete_template(db: Session, user: CurrentUser, template_id: int) -> None:
    _require_staff(user)
    row = _get_active(db, template_id)
    _require_editor(user, row)
    repository.update_template(
        db,
        template_id,
        {"status": "disabled", "update_time": _now()},
    )
    db.commit()


def extract_template(
    db: Session,
    user: CurrentUser,
    file: UploadFile,
) -> DeadlineTemplateExtractResult:
    _require_staff(user)
    ref = file_service.upload(db, user, file)
    _, path = file_service.accessible(db, user, ref.file_id)
    return DeadlineTemplateExtractResult(
        items=extraction.workflow(user.id, path)
    )


def _can_manage_deadlines(db: Session, user: CurrentUser, student_id: int) -> bool:
    if user.role_code == "admin":
        return True
    if user.role_code != "team_leader":
        return False
    student = academic_repository.student_by_id(db, student_id)
    return student is not None and student["class_teacher_id"] == user.id


def apply_template(
    db: Session,
    user: CurrentUser,
    template_id: int,
    body: DeadlineTemplateApplyRequest,
) -> DeadlineTemplateApplyResult:
    _require_staff(user)
    row = _get_active(db, template_id)
    item_rows = repository.items_for(db, template_id)
    if not item_rows:
        raise AppError("INVALID_REQUEST", 400, "模板没有可套用的条目")
    items = [
        {
            "title": item["title"],
            "deadline_type": item["deadline_type"],
            "description": item["description"],
            "offset_days": item["offset_days"],
            "reminder_enabled": bool(item["reminder_enabled"]),
            "reminder_days": _normalize_days(item["reminder_days"]),
        }
        for item in item_rows
    ]
    student_ids = list(dict.fromkeys(body.student_ids))

    if len(student_ids) == 1:
        student_id = student_ids[0]
        if academic_repository.student_by_id(db, student_id) is None:
            raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
        if not _can_manage_deadlines(db, user, student_id):
            raise _forbidden("无权为该学生套用节点模板")

    results: list[DeadlineTemplateApplyStudent] = []
    inserted_total = skipped_total = 0
    for student_id in student_ids:
        if academic_repository.student_by_id(db, student_id) is None:
            results.append(DeadlineTemplateApplyStudent(
                student_id=student_id,
                error="学生不存在",
            ))
            continue
        if not _can_manage_deadlines(db, user, student_id):
            results.append(DeadlineTemplateApplyStudent(
                student_id=student_id,
                error="无权为该学生套用节点模板",
            ))
            continue
        try:
            inserted, skipped = academic_service.add_template_deadlines(
                db,
                student_id=student_id,
                template_id=row["id"],
                items=items,
                base_date=body.base_date,
            )
        except AppError as exc:
            db.rollback()
            results.append(DeadlineTemplateApplyStudent(
                student_id=student_id,
                error=exc.message,
            ))
            continue
        except Exception:
            db.rollback()
            results.append(DeadlineTemplateApplyStudent(
                student_id=student_id,
                error="套用失败",
            ))
            continue
        inserted_total += inserted
        skipped_total += skipped
        results.append(DeadlineTemplateApplyStudent(
            student_id=student_id,
            inserted=inserted,
            skipped=skipped,
        ))
    return DeadlineTemplateApplyResult(
        students=results,
        inserted_total=inserted_total,
        skipped_total=skipped_total,
    )
