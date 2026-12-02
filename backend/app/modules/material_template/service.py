"""材料模板：增删改查、AI 抽取预览、套用到学生材料清单。

权限：
- 模板全员员工可见，任何员工可建；改/删仅创建者或 admin。
- 套用沿用 15C 材料权限（admin / 该学生班主任 / 该学生负责顾问）。
- 学生不能访问任何模板接口。
"""

from datetime import datetime

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.file import service as file_service
from app.modules.material import repository as material_repository
from app.modules.material import service as material_service
from app.modules.material_template import extraction, repository
from app.modules.material_template.schemas import (
    MaterialTemplate,
    MaterialTemplateApplyRequest,
    MaterialTemplateApplyResult,
    MaterialTemplateApplyStudent,
    MaterialTemplateCreateRequest,
    MaterialTemplateExtractResult,
    MaterialTemplateItem,
    MaterialTemplateList,
    MaterialTemplateUpdateRequest,
)

_STAFF_ROLES = {"admin", "manager", "team_leader", "employee"}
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
        raise AppError("NOT_FOUND", 404, "模板不存在")
    return row


def _item_out(row) -> MaterialTemplateItem:
    return MaterialTemplateItem(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        required=bool(row["required"]),
        format_hint=row["format_hint"],
        sort_order=row["sort_order"],
    )


def _out(db: Session, row) -> MaterialTemplate:
    return MaterialTemplate(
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
        name = (_field(item, "name") or "").strip()
        if not name:
            raise AppError("INVALID_REQUEST", 400, "条目名称不能为空")
        result.append({
            "name": name,
            "description": (_field(item, "description") or "").strip() or None,
            "required": bool(_field(item, "required")),
            "format_hint": (_field(item, "format_hint") or "").strip() or None,
        })
    return result


def list_templates(db: Session, user: CurrentUser) -> MaterialTemplateList:
    _require_staff(user)
    return MaterialTemplateList(
        items=[_out(db, row) for row in repository.list_templates(db)]
    )


def get_template(db: Session, user: CurrentUser, template_id: int) -> MaterialTemplate:
    _require_staff(user)
    return _out(db, _get_active(db, template_id))


def create_template(
    db: Session, user: CurrentUser, body: MaterialTemplateCreateRequest,
) -> MaterialTemplate:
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
    db: Session, user: CurrentUser, template_id: int, body: MaterialTemplateUpdateRequest,
) -> MaterialTemplate:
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

    if items is not None:
        clean_items = _clean_items(items)
    else:
        clean_items = None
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
    repository.update_template(db, template_id, {"status": "disabled", "update_time": _now()})
    db.commit()


def extract_template(
    db: Session, user: CurrentUser, file: UploadFile,
) -> MaterialTemplateExtractResult:
    _require_staff(user)
    ref = file_service.upload(db, user, file)
    _, path = file_service.accessible(db, user, ref.file_id)
    return MaterialTemplateExtractResult(items=extraction.workflow(user.id, path))


def _material_items(rows) -> list[dict]:
    result = []
    for row in rows:
        description = (row["description"] or "").strip()
        hint = (row["format_hint"] or "").strip()
        if hint:
            label = f"格式要求：{hint}"
            description = f"{description}\n{label}" if description else label
        result.append({
            "name": row["name"],
            "description": description or None,
            "required": bool(row["required"]),
        })
    return result


def apply_template(
    db: Session, user: CurrentUser, template_id: int, body: MaterialTemplateApplyRequest,
) -> MaterialTemplateApplyResult:
    _require_staff(user)
    row = _get_active(db, template_id)
    item_rows = repository.items_for(db, template_id)
    if not item_rows:
        raise AppError("INVALID_REQUEST", 400, "模板没有可套用的条目")
    items = _material_items(item_rows)
    student_ids = list(dict.fromkeys(body.student_ids))

    if len(student_ids) == 1:
        student_id = student_ids[0]
        if material_repository.student_by_id(db, student_id) is None:
            raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
        if not material_service.can_manage_student(db, user, student_id):
            raise _forbidden("无权为该学生套用模板")

    results: list[MaterialTemplateApplyStudent] = []
    inserted_total = skipped_total = 0
    for student_id in student_ids:
        if material_repository.student_by_id(db, student_id) is None:
            results.append(MaterialTemplateApplyStudent(student_id=student_id, error="学生不存在"))
            continue
        if not material_service.can_manage_student(db, user, student_id):
            results.append(MaterialTemplateApplyStudent(
                student_id=student_id, error="无权为该学生套用模板",
            ))
            continue
        try:
            inserted, skipped = material_service.add_template_items(
                db,
                student_id=student_id,
                creator_id=user.id,
                template_id=row["id"],
                items=items,
            )
        except AppError as exc:
            db.rollback()
            results.append(MaterialTemplateApplyStudent(student_id=student_id, error=exc.message))
            continue
        except Exception:
            db.rollback()
            results.append(MaterialTemplateApplyStudent(student_id=student_id, error="套用失败"))
            continue
        inserted_total += inserted
        skipped_total += skipped
        results.append(MaterialTemplateApplyStudent(
            student_id=student_id, inserted=inserted, skipped=skipped,
        ))
    return MaterialTemplateApplyResult(
        students=results, inserted_total=inserted_total, skipped_total=skipped_total,
    )
