from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
    select,
)
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.lead.repository import sys_user

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

student_info = Table(
    "student_info",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("user_id", BigInteger, nullable=False),
    Column("student_no", String(32)),
    Column("school", String(128)),
    Column("major", String(128)),
    Column("grade", String(32)),
    Column("abroad_country", String(64)),
    Column("class_teacher_id", BigInteger),
    Column("enroll_date", Date),
    Column("status", String(16), nullable=False, server_default="active"),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

student_admin_service = Table(
    "student_admin_service",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("service_type", String(16), nullable=False),
    Column("leave_type", String(16)),
    Column("start_time", DateTime),
    Column("end_time", DateTime),
    Column("reason", Text),
    Column("attachment_url", String(512)),
    Column("status", String(16), nullable=False, server_default="pending"),
    Column("approver_id", BigInteger),
    Column("approval_comment", String(512)),
    Column("approval_time", DateTime),
    Column("related_academic_id", BigInteger),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
)

application_progress = Table(
    "application_progress",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("target_school", String(128), nullable=False),
    Column("target_major", String(128)),
    Column("stage", String(32), nullable=False, server_default="document_prep"),
    Column("progress_detail", Text),
    Column("deadline", Date),
    Column("next_action", String(255)),
    Column("handler_id", BigInteger),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)


def student_by_user(db: Session, user_id: int):
    return db.execute(
        select(student_info).where(student_info.c.user_id == user_id)
    ).mappings().one_or_none()


def student_by_id(db: Session, student_id: int):
    return db.execute(
        select(student_info).where(student_info.c.id == student_id)
    ).mappings().one_or_none()


def lock_student(db: Session, student_id: int):
    return db.execute(
        select(student_info).where(student_info.c.id == student_id).with_for_update()
    ).mappings().one_or_none()


def user_name(db: Session, user_id: int) -> str | None:
    return db.execute(
        select(sys_user.c.real_name).where(sys_user.c.id == user_id)
    ).scalar_one_or_none()


def student_profile(db: Session, student_id: int):
    teacher = sys_user.alias("class_teacher")
    return db.execute(
        select(
            student_info,
            sys_user.c.real_name,
            sys_user.c.username,
            sys_user.c.contact_info,
            teacher.c.real_name.label("class_teacher_name"),
        ).join(sys_user, sys_user.c.id == student_info.c.user_id)
        .outerjoin(teacher, teacher.c.id == student_info.c.class_teacher_id)
        .where(student_info.c.id == student_id)
    ).mappings().one_or_none()


def count_students(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(student_info).where(*conditions)
    return int(db.execute(stmt).scalar_one())


def list_students(db: Session, conditions: list, offset: int, limit: int):
    teacher = sys_user.alias("class_teacher")
    stmt = (
        select(
            student_info,
            sys_user.c.real_name,
            sys_user.c.username,
            teacher.c.real_name.label("class_teacher_name"),
        )
        .select_from(
            student_info
            .join(sys_user, sys_user.c.id == student_info.c.user_id)
            .outerjoin(teacher, teacher.c.id == student_info.c.class_teacher_id)
        )
        .where(*conditions)
        .order_by(student_info.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def update_student(db: Session, student_id: int, values: dict) -> None:
    audit.update_rows(db, student_info, student_info.c.id == student_id, values)


def department_student_ids(department: str | None):
    teachers = select(sys_user.c.id).where(sys_user.c.department == department,
                                          sys_user.c.user_type == "employee")
    return select(student_info.c.id).where(student_info.c.class_teacher_id.in_(teachers), bool(department))


def class_student_ids(user_id: int):
    return select(student_info.c.id).where(student_info.c.class_teacher_id == user_id)


def handler_student_ids(user_id: int):
    return (
        select(application_progress.c.student_id)
        .where(application_progress.c.handler_id == user_id)
        .distinct()
    )


def insert_leave(db: Session, values: dict) -> int:
    result = audit.insert_row(db, student_admin_service, values)
    return int(result.inserted_primary_key[0])


def pending_leaves_for_transfer(db: Session, student_id: int):
    stmt = (
        select(student_admin_service)
        .where(
            student_admin_service.c.student_id == student_id,
            student_admin_service.c.service_type == "leave",
            student_admin_service.c.status == "pending",
        )
        .order_by(student_admin_service.c.id)
        .with_for_update()
    )
    return db.execute(stmt).mappings().all()


def get_leave(db: Session, leave_id: int, *, lock: bool = False):
    stmt = select(student_admin_service).where(
        student_admin_service.c.id == leave_id, student_admin_service.c.service_type == "leave")
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def list_leaves(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    if sort:
        col = (student_admin_service.c.start_time if sort[0] == "start_time"
               else student_admin_service.c.create_time)
        primary = col.desc() if sort[1] else col.asc()
    else:
        primary = student_admin_service.c.create_time.desc()
    stmt = (
        select(student_admin_service)
        .where(*conditions)
        .order_by(primary, student_admin_service.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def count_leaves(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(student_admin_service).where(*conditions)
    return int(db.execute(stmt).scalar_one())


def update_leave(db: Session, leave_id: int, values: dict) -> None:
    audit.update_rows(
        db, student_admin_service, student_admin_service.c.id == leave_id, values
    )
