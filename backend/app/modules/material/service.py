"""申请材料清单。

读取范围与员工花名册一致：管理员看全部、主管看本部门、组长看本班、
员工看负责顾问或本人担任班主任的学生。写入仍只允许管理员、该学生班主任
或负责顾问；主管的部门读取权限不会自动获得新增、审核、修改和作废权限。

所有写入都走 audit.insert_row / audit.update_rows；材料文件下载复用本模块
的读取权限判定，不放宽底层 file.service.accessible()。
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import literal, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.file import repository as file_repository
from app.modules.file import service as file_service
from app.modules.material import repository
from app.modules.material.schemas import (
    MaterialOverview,
    MaterialOverviewItem,
    MaterialOverviewSummary,
    MaterialOverviewStatus,
    StudentMaterial,
    StudentMaterialCreateRequest,
    StudentMaterialList,
    StudentMaterialReviewRequest,
    StudentMaterialUpdateRequest,
)
from app.modules.student_service import scopes

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_STAFF_ROLES = {"admin", "manager", "team_leader", "employee"}
_UPLOADABLE = {"pending", "returned"}


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _out(row) -> StudentMaterial:
    return StudentMaterial.model_validate(dict(row))


def _forbidden(message: str = "无权访问该学生的材料") -> AppError:
    return AppError("FORBIDDEN", 403, message)


def can_manage_student(db: Session, user: CurrentUser, student_id: int) -> bool:
    """admin、该学生的班主任、或该学生任一申请的负责顾问。"""
    if user.role_code not in _STAFF_ROLES:
        return False
    if user.role_code == "admin":
        return True
    student = repository.student_by_id(db, student_id)
    if student is None:
        return False
    if student["class_teacher_id"] == user.id:
        return True
    return repository.is_handler(db, student_id, user.id)


def can_view_student(db: Session, user: CurrentUser, student_id: int) -> bool:
    if user.role_code not in _STAFF_ROLES:
        return False
    visible = scopes.student_ids_for(user)
    if visible is None:
        return True
    return bool(db.scalar(select(literal(student_id).in_(visible))))


def _require_manage(db: Session, user: CurrentUser, student_id: int) -> None:
    if not can_manage_student(db, user, student_id):
        raise _forbidden()


def _require_view(db: Session, user: CurrentUser, student_id: int) -> None:
    if not can_view_student(db, user, student_id):
        raise _forbidden()


def _require_own_student(db: Session, user: CurrentUser):
    if user.role_code != "student":
        raise _forbidden("该操作仅限学生本人")
    student = repository.student_by_user(db, user.id)
    if student is None:
        raise AppError("NOT_A_STUDENT", 403, "未找到当前用户的学生档案")
    return student


def _get_material(db: Session, material_id: int, *, lock: bool = False):
    row = repository.get_material(db, material_id, lock=lock)
    if row is None:
        raise AppError("NOT_FOUND", 404, "材料不存在")
    return row


def _require_material_manager(db: Session, user: CurrentUser, material) -> None:
    if not can_manage_student(db, user, material["student_id"]):
        raise _forbidden()


def list_student_materials(db: Session, user: CurrentUser, student_id: int) -> StudentMaterialList:
    if repository.student_by_id(db, student_id) is None:
        raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
    _require_view(db, user, student_id)
    audit.record_read("student_info", student_id)
    rows = repository.list_materials(db, student_id)
    return StudentMaterialList(
        items=[_out(row) for row in rows],
        can_manage=can_manage_student(db, user, student_id),
    )


def list_my_materials(db: Session, user: CurrentUser) -> StudentMaterialList:
    student = _require_own_student(db, user)
    audit.record_read("student_info", student["id"])
    rows = repository.list_materials(db, student["id"], include_void=False)
    return StudentMaterialList(items=[_out(row) for row in rows])


def get_material_overview(
    db: Session, user: CurrentUser, *,
    status: MaterialOverviewStatus, page: int, page_size: int,
) -> MaterialOverview:
    if user.role_code not in _STAFF_ROLES:
        raise _forbidden("学生端已有自己的材料页")
    scope = scopes.student_ids_for(user)
    summary = repository.material_overview_summary(db, scope=scope)
    total = repository.count_material_overview(db, scope=scope, status=status)
    rows = repository.list_material_overview(
        db, scope=scope, status=status,
        offset=(page - 1) * page_size, limit=page_size,
    )
    items = [
        MaterialOverviewItem(
            material_id=row["material_id"],
            student_id=row["student_id"],
            student_name=row["student_name"] or f"学生#{row['student_id']}",
            name=row["name"],
            required=bool(row["required"]),
            status=row["status"],
            file_name=row["file_name"],
            upload_time=row["upload_time"],
            review_time=row["review_time"],
            review_comment=row["review_comment"],
            update_time=row["update_time"],
        )
        for row in rows
    ]
    audit.record_read("student_material_overview")
    return MaterialOverview(
        page=page,
        page_size=page_size,
        total=total,
        summary=MaterialOverviewSummary(**summary),
        items=items,
    )


def add_material_item(
    db: Session,
    *,
    student_id: int,
    name: str,
    creator_id: int,
    description: str | None = None,
    required: bool = True,
    progress_id: int | None = None,
    template_id: int | None = None,
    commit: bool = True,
) -> int:
    """往学生材料清单追加一项。

    15D 材料模板套用会复用这个函数；调用方负责先完成权限与存在性校验。
    """
    clean_name = (name or "").strip()
    if not clean_name:
        raise AppError("INVALID_REQUEST", 400, "材料名称不能为空")
    if len(clean_name) > 255:
        raise AppError("INVALID_REQUEST", 400, "材料名称不超过 255 个字")
    now = _now()
    material_id = repository.insert_material(db, {
        "student_id": student_id,
        "progress_id": progress_id,
        "template_id": template_id,
        "name": clean_name,
        "description": description,
        "required": 1 if required else 0,
        "status": "pending",
        "creator_id": creator_id,
        "create_time": now,
        "update_time": now,
    })
    if commit:
        db.commit()
    return material_id


def add_template_items(
    db: Session,
    *,
    student_id: int,
    creator_id: int,
    template_id: int,
    items: list[dict],
) -> tuple[int, int]:
    """把模板条目复制进学生清单，返回 (新增数, 跳过数)。

    同名（trim 后完全一致）的非作废材料跳过，不重复插入；调用方负责权限校验。
    逐条调用 add_material_item，审计仍落在 student_material 的插入记录上。
    """
    existing = {
        (row["name"] or "").strip()
        for row in repository.list_materials(db, student_id, include_void=False)
    }
    inserted = skipped = 0
    for item in items:
        name = (item.get("name") or "").strip()
        if name in existing:
            skipped += 1
            continue
        add_material_item(
            db,
            student_id=student_id,
            name=name,
            creator_id=creator_id,
            description=item.get("description"),
            required=bool(item.get("required", True)),
            template_id=template_id,
            commit=False,
        )
        existing.add(name)
        inserted += 1
    db.commit()
    return inserted, skipped


def create_material(
    db: Session, user: CurrentUser, student_id: int, body: StudentMaterialCreateRequest,
) -> StudentMaterial:
    if repository.student_by_id(db, student_id) is None:
        raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
    _require_manage(db, user, student_id)
    if body.progress_id is not None and not repository.progress_belongs_to(
        db, body.progress_id, student_id
    ):
        raise AppError("INVALID_REQUEST", 400, "关联的申请进度不属于该学生")
    description = body.description.strip() if isinstance(body.description, str) else None
    material_id = add_material_item(
        db,
        student_id=student_id,
        name=body.name,
        creator_id=user.id,
        description=description or None,
        required=body.required,
        progress_id=body.progress_id,
    )
    return _out(_get_material(db, material_id))


def update_material(
    db: Session, user: CurrentUser, material_id: int, body: StudentMaterialUpdateRequest,
) -> StudentMaterial:
    row = _get_material(db, material_id, lock=True)
    _require_material_manager(db, user, row)
    if row["status"] == "void":
        raise AppError("INVALID_STATUS_TRANSITION", 400, "已作废的材料不能再修改")

    values = body.model_dump(exclude_unset=True)
    if ("name" in values and values["name"] is None) or (
        "required" in values and values["required"] is None
    ):
        raise AppError("INVALID_REQUEST", 400, "名称与是否必需不能为空")
    if "name" in values and values["name"] is not None:
        values["name"] = values["name"].strip()
        if not values["name"]:
            raise AppError("INVALID_REQUEST", 400, "材料名称不能为空")
    if "description" in values and isinstance(values["description"], str):
        values["description"] = values["description"].strip() or None
    if not values:
        return _out(row)
    values["update_time"] = _now()
    repository.update_material(db, material_id, values)
    db.commit()
    return _out(_get_material(db, material_id))


def void_material(db: Session, user: CurrentUser, material_id: int) -> StudentMaterial:
    row = _get_material(db, material_id, lock=True)
    _require_material_manager(db, user, row)
    if row["status"] == "void":
        raise AppError("INVALID_STATUS_TRANSITION", 409, "该材料已作废")
    repository.update_material(db, material_id, {"status": "void", "update_time": _now()})
    db.commit()
    return _out(_get_material(db, material_id))


def delete_material(db: Session, user: CurrentUser, material_id: int) -> None:
    row = _get_material(db, material_id, lock=True)
    _require_material_manager(db, user, row)
    # 学生上传后不可删除；只有尚未上传的待传项允许硬删除。
    if row["status"] != "pending" or row["file_key"] is not None:
        raise AppError("INVALID_STATUS_TRANSITION", 400, "已上传的材料不能删除，请改用作废")
    result = repository.delete_material_if_pending(db, material_id, row["student_id"])
    if not result.rowcount:
        db.rollback()
        raise AppError("INVALID_STATUS_TRANSITION", 409, "材料状态已变化，请刷新后重试")
    db.commit()


def review_material(
    db: Session, user: CurrentUser, material_id: int, body: StudentMaterialReviewRequest,
) -> StudentMaterial:
    row = _get_material(db, material_id, lock=True)
    _require_material_manager(db, user, row)
    if row["status"] != "uploaded":
        raise AppError("INVALID_STATUS_TRANSITION", 400, "只有待审核的材料可以审核")

    comment = (body.comment or "").strip()
    if body.decision == "returned" and not comment:
        raise AppError("INVALID_REQUEST", 400, "需补交时必须填写备注")
    repository.update_material(db, material_id, {
        "status": body.decision,
        "reviewer_id": user.id,
        "review_time": _now(),
        "review_comment": comment or None,
        "update_time": _now(),
    })
    db.commit()
    return _out(_get_material(db, material_id))


def _remove_written_file(ref) -> None:
    """材料更新失败时清掉刚写入的文件；路径规则与 file.service.upload 一致。"""
    suffix = Path(ref.original_name).suffix.lower()
    path = Path(get_settings().upload_dir) / (ref.file_id + suffix)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def upload_material(
    db: Session, user: CurrentUser, material_id: int, file: UploadFile,
) -> StudentMaterial:
    student = _require_own_student(db, user)
    row = _get_material(db, material_id, lock=True)
    if row["student_id"] != student["id"]:
        raise _forbidden("只能上传自己的材料")
    if row["status"] not in _UPLOADABLE:
        raise AppError("INVALID_STATUS_TRANSITION", 400, "当前状态不能上传材料")

    # 不提交文件记录：与材料状态更新同一事务，避免提前释放锁后并发作废被覆盖。
    ref = file_service.upload(db, user, file, commit=False)
    now = _now()
    result = repository.update_material_if(db, material_id, student["id"], _UPLOADABLE, {
        "status": "uploaded",
        "file_id": repository.uploaded_file_id(db, ref.file_id),
        "file_key": ref.file_id,
        "file_name": ref.original_name,
        "upload_time": now,
        "reviewer_id": None,
        "review_time": None,
        "review_comment": None,
        "update_time": now,
    })
    if not result.rowcount:
        db.rollback()
        _remove_written_file(ref)
        raise AppError("INVALID_STATUS_TRANSITION", 409, "材料状态已变化，请刷新后重试")
    db.commit()
    return _out(_get_material(db, material_id))


def ensure_file_access(db: Session, user: CurrentUser, material) -> None:
    """材料文件的唯一权限判定；通用 /files 入口也会复用它。"""
    if user.role_code == "student":
        student = repository.student_by_user(db, user.id)
        allowed = student is not None and student["id"] == material["student_id"]
    else:
        allowed = can_view_student(db, user, material["student_id"])
    if not allowed:
        raise _forbidden("无权下载该材料文件")


def material_file(db: Session, user: CurrentUser, material_id: int):
    """材料文件下载：先按材料权限判定，再取文件内容。

    不能调用 file.service.accessible()——那条规则允许同部门主管，
    对材料来说过宽。
    """
    row = _get_material(db, material_id)
    ensure_file_access(db, user, row)
    if not row["file_key"]:
        raise AppError("NOT_FOUND", 404, "材料尚未上传")

    file_row = file_repository.find(db, row["file_key"])
    if file_row is None:
        raise AppError("NOT_FOUND", 404, "材料文件不存在")
    root = Path(get_settings().upload_dir).resolve()
    path = (root / file_row["rel_path"]).resolve()
    if path.parent != root or not path.is_file():
        raise AppError("NOT_FOUND", 404, "材料文件不存在")
    audit.record_read("student_material", material_id)
    return file_row, path
