from sqlalchemy import (
    BigInteger, Column, DateTime, Integer, MetaData, String, Table, and_, case, func, select,
)
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.file.repository import files as uploaded_file
from app.modules.student_service.repository import application_progress, student_info, sys_user

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

# 材料清单独立成表；文件内容仍复用 uploaded_file，只在这里记录业务关联。
student_material = Table(
    "student_material",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("progress_id", BigInteger),
    Column("template_id", BigInteger),
    Column("name", String(255), nullable=False),
    Column("description", String(1000)),
    Column("required", Integer, nullable=False, server_default="1"),
    Column("status", String(16), nullable=False, server_default="pending"),
    Column("file_id", BigInteger),
    Column("file_key", String(64)),
    Column("file_name", String(255)),
    Column("upload_time", DateTime),
    Column("reviewer_id", BigInteger),
    Column("review_time", DateTime),
    Column("review_comment", String(512)),
    Column("creator_id", BigInteger, nullable=False),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
)


def student_by_id(db: Session, student_id: int):
    return db.execute(
        select(student_info).where(student_info.c.id == student_id)
    ).mappings().one_or_none()


def student_by_user(db: Session, user_id: int):
    return db.execute(
        select(student_info).where(student_info.c.user_id == user_id)
    ).mappings().one_or_none()


def is_handler(db: Session, student_id: int, user_id: int) -> bool:
    stmt = select(application_progress.c.id).where(
        application_progress.c.student_id == student_id,
        application_progress.c.handler_id == user_id,
    ).limit(1)
    return db.execute(stmt).first() is not None


def progress_belongs_to(db: Session, progress_id: int, student_id: int) -> bool:
    stmt = select(application_progress.c.id).where(
        application_progress.c.id == progress_id,
        application_progress.c.student_id == student_id,
    )
    return db.execute(stmt).first() is not None


def list_materials(db: Session, student_id: int, *, include_void: bool = True):
    stmt = select(student_material).where(student_material.c.student_id == student_id)
    if not include_void:
        stmt = stmt.where(student_material.c.status != "void")
    stmt = stmt.order_by(student_material.c.id.asc())
    return db.execute(stmt).mappings().all()


def _overview_conditions(scope, status: str):
    conditions = [student_material.c.status != "void"]
    if scope is not None:
        conditions.append(student_material.c.student_id.in_(scope))
    if status == "todo":
        conditions.append(student_material.c.status.in_(("pending", "uploaded", "returned")))
    elif status != "all":
        conditions.append(student_material.c.status == status)
    return conditions


def material_overview_summary(db: Session, *, scope) -> dict[str, int]:
    stmt = (
        select(student_material.c.status, func.count())
        .where(*_overview_conditions(scope, "all"))
        .group_by(student_material.c.status)
    )
    return {str(status): int(count) for status, count in db.execute(stmt).all()}


def count_material_overview(db: Session, *, scope, status: str) -> int:
    stmt = select(func.count()).select_from(student_material).where(
        *_overview_conditions(scope, status)
    )
    return int(db.execute(stmt).scalar_one())


def list_material_overview(
    db: Session, *, scope, status: str, offset: int, limit: int,
):
    priority = case(
        (student_material.c.status == "uploaded", 0),
        (student_material.c.status == "returned", 1),
        (student_material.c.status == "pending", 2),
        else_=3,
    )
    stmt = (
        select(
            student_material.c.id.label("material_id"),
            student_material.c.student_id,
            sys_user.c.real_name.label("student_name"),
            student_material.c.name,
            student_material.c.required,
            student_material.c.status,
            student_material.c.file_name,
            student_material.c.upload_time,
            student_material.c.review_time,
            student_material.c.review_comment,
            student_material.c.update_time,
        )
        .select_from(
            student_material
            .join(student_info, student_info.c.id == student_material.c.student_id)
            .outerjoin(sys_user, sys_user.c.id == student_info.c.user_id)
        )
        .where(*_overview_conditions(scope, status))
        .order_by(
            priority.asc(),
            student_material.c.update_time.desc(),
            student_material.c.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def get_material(db: Session, material_id: int, *, lock: bool = False):
    stmt = select(student_material).where(student_material.c.id == material_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def insert_material(db: Session, values: dict) -> int:
    result = audit.insert_row(db, student_material, values)
    return int(result.inserted_primary_key[0])


def update_material(db: Session, material_id: int, values: dict) -> None:
    audit.update_rows(db, student_material, student_material.c.id == material_id, values)


def update_material_if(
    db: Session, material_id: int, student_id: int, statuses: tuple[str, ...], values: dict,
):
    """条件更新：并发下状态已被改动时不覆盖，返回 rowcount 供调用方判定。"""
    condition = and_(
        student_material.c.id == material_id,
        student_material.c.student_id == student_id,
        student_material.c.status.in_(statuses),
    )
    return audit.update_rows(db, student_material, condition, values)


def delete_material(db: Session, material_id: int) -> None:
    db.execute(student_material.delete().where(student_material.c.id == material_id))


def delete_material_if_pending(db: Session, material_id: int, student_id: int):
    """仅当仍为待上传且无文件时才硬删；返回 rowcount 供调用方判定。"""
    condition = and_(
        student_material.c.id == material_id,
        student_material.c.student_id == student_id,
        student_material.c.status == "pending",
        student_material.c.file_key.is_(None),
    )
    return db.execute(student_material.delete().where(condition))


def material_by_file_key(db: Session, file_key: str):
    return db.execute(
        select(student_material).where(student_material.c.file_key == file_key).limit(1)
    ).mappings().first()


def uploaded_file_id(db: Session, file_key: str) -> int | None:
    return db.execute(
        select(uploaded_file.c.id).where(uploaded_file.c.file_key == file_key)
    ).scalar_one_or_none()
