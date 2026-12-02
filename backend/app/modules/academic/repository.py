from datetime import datetime, timedelta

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
    UniqueConstraint,
    and_,
    case,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Session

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
    Column("status", String(16), nullable=False, server_default="active"),
)

sys_user = Table(
    "sys_user",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("real_name", String(64)),
    Column("user_type", String(16)),
    Column("department", String(128)),
    Column("status", String(16)),
    Column("role_id", BigInteger),
)

sys_role = Table(
    "sys_role",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("role_code", String(32)),
    Column("status", Integer),
)

academic_deadline = Table(
    "academic_deadline",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger),
    Column("deadline_type", String(16), nullable=False),
    Column("title", String(255), nullable=False),
    Column("description", Text),
    Column("deadline", DateTime, nullable=False),
    Column("reminder_enabled", Integer),
    Column("reminder_days", Text),
    Column("template_id", BigInteger),
    Column("status", String(16), nullable=False, server_default="pending"),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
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
    Column("ack_stage", String(32)),
    Column("ack_next_action", String(255)),
    Column("ack_time", DateTime),
    Column("ack_user_id", BigInteger),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

academic_deadline_completion = Table(
    "academic_deadline_completion",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("deadline_id", BigInteger, nullable=False),
    Column("student_id", BigInteger, nullable=False),
    Column("done", Integer, nullable=False, server_default="0"),
    Column("done_by", BigInteger),
    Column("done_time", DateTime),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
    UniqueConstraint("deadline_id", "student_id", name="uk_deadline_student"),
)

academic_deadline_reminder = Table(
    "academic_deadline_reminder",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("deadline_id", BigInteger, nullable=False),
    Column("student_id", BigInteger, nullable=False),
    Column("days_before", Integer, nullable=False),
    Column("status", String(16), nullable=False, server_default="sent"),
    Column("create_time", DateTime),
    UniqueConstraint("deadline_id", "student_id", "days_before",
                     name="uk_deadline_student_days"),
)

_STAGE_ORDER = case(
    (application_progress.c.stage == "document_prep", 0),
    (application_progress.c.stage == "submitted", 1),
    (application_progress.c.stage == "under_review", 2),
    (application_progress.c.stage == "offer_received", 3),
    (application_progress.c.stage == "visa_processing", 4),
    (application_progress.c.stage == "enrolled", 5),
    else_=99,
)


def student_by_user(db: Session, user_id: int, *, lock: bool = False):
    stmt = select(student_info).where(student_info.c.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def student_by_id(db: Session, student_id: int):
    return db.execute(
        select(student_info).where(student_info.c.id == student_id)
    ).mappings().one_or_none()


def list_students(db: Session):
    return db.execute(
        select(student_info.c.id, student_info.c.user_id, student_info.c.status)
        .order_by(student_info.c.id.asc())
    ).mappings().all()


def handler_by_id(db: Session, user_id: int):
    return db.execute(
        select(sys_user, sys_role.c.role_code)
        .select_from(
            sys_user.join(sys_role, sys_user.c.role_id == sys_role.c.id)
        )
        .where(sys_user.c.id == user_id)
    ).mappings().one_or_none()


# ---------------- 申请进度 ----------------

def list_progress(db: Session, student_id: int):
    stmt = (
        select(
            application_progress.c.id,
            application_progress.c.student_id,
            application_progress.c.target_school,
            application_progress.c.target_major,
            application_progress.c.stage,
            application_progress.c.progress_detail,
            application_progress.c.deadline,
            application_progress.c.next_action,
            application_progress.c.handler_id,
            application_progress.c.ack_stage,
            application_progress.c.ack_next_action,
            application_progress.c.ack_time,
            sys_user.c.real_name.label("handler_name"),
        )
        .select_from(
            application_progress.outerjoin(
                sys_user, application_progress.c.handler_id == sys_user.c.id
            )
        )
        .where(application_progress.c.student_id == student_id)
        .order_by(_STAGE_ORDER, application_progress.c.id.asc())
    )
    return db.execute(stmt).mappings().all()


def get_progress(db: Session, progress_id: int, *, lock: bool = False):
    stmt = select(application_progress).where(application_progress.c.id == progress_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def insert_progress(db: Session, values: dict) -> int:
    from app.core import audit

    result = audit.insert_row(db, application_progress, values)
    return int(result.inserted_primary_key[0])


def update_progress(db: Session, progress_id: int, values: dict) -> None:
    from app.core import audit

    audit.update_rows(db, application_progress,
                      application_progress.c.id == progress_id, values)


# ---------------- 学业节点 ----------------

def get_deadline(db: Session, deadline_id: int, *, lock: bool = False):
    stmt = select(academic_deadline).where(academic_deadline.c.id == deadline_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def list_deadlines(db: Session, student_id: int):
    completion = academic_deadline_completion
    stmt = (
        select(
            academic_deadline,
            completion.c.done.label("completion_done"),
            completion.c.done_time.label("completion_done_time"),
        )
        .select_from(
            academic_deadline.outerjoin(
                completion,
                and_(
                    completion.c.deadline_id == academic_deadline.c.id,
                    completion.c.student_id == student_id,
                ),
            )
        )
        .where(
            (academic_deadline.c.student_id == student_id)
            | (academic_deadline.c.student_id.is_(None))
        )
        .order_by(academic_deadline.c.deadline.asc(), academic_deadline.c.id.asc())
    )
    return db.execute(stmt).mappings().all()


def list_all_deadlines(db: Session):
    return db.execute(
        select(academic_deadline).order_by(
            academic_deadline.c.deadline.asc(), academic_deadline.c.id.asc())
    ).mappings().all()


# ---------------- 跨学生节点总览 ----------------

def _overview_query(scope, now: datetime, time_range: str, deadline_type: str | None,
                    incomplete_only: bool):
    """Build the shared FROM clause and WHERE conditions for student deadlines."""
    completion = academic_deadline_completion
    done = or_(completion.c.done == 1, academic_deadline.c.status == "done")
    # NULL-safe negation: a missing completion row must count as "not done".
    not_done = and_(
        or_(completion.c.done.is_(None), completion.c.done != 1),
        academic_deadline.c.status != "done",
    )
    from_clause = (
        academic_deadline
        .join(student_info, student_info.c.id == academic_deadline.c.student_id)
        .outerjoin(sys_user, sys_user.c.id == student_info.c.user_id)
        .outerjoin(
            completion,
            and_(
                completion.c.deadline_id == academic_deadline.c.id,
                completion.c.student_id == academic_deadline.c.student_id,
            ),
        )
    )
    conditions = [academic_deadline.c.student_id.isnot(None)]
    if scope is not None:
        conditions.append(academic_deadline.c.student_id.in_(scope))
    if deadline_type is not None:
        conditions.append(academic_deadline.c.deadline_type == deadline_type)
    if time_range == "overdue":
        conditions.append(and_(academic_deadline.c.deadline <= now, not_done))
    elif time_range == "week":
        conditions.append(and_(
            academic_deadline.c.deadline >= now,
            academic_deadline.c.deadline <= now + timedelta(days=7),
        ))
    elif time_range == "month":
        conditions.append(and_(
            academic_deadline.c.deadline >= now,
            academic_deadline.c.deadline <= now + timedelta(days=30),
        ))
    if incomplete_only:
        conditions.append(not_done)
    return from_clause, conditions, done


def count_student_deadline_overview(db: Session, *, scope, now: datetime,
                                    time_range: str, deadline_type: str | None,
                                    incomplete_only: bool) -> int:
    from_clause, conditions, _ = _overview_query(
        scope, now, time_range, deadline_type, incomplete_only)
    stmt = select(func.count()).select_from(from_clause).where(*conditions)
    return int(db.execute(stmt).scalar_one())


def list_student_deadline_overview(db: Session, *, scope, now: datetime,
                                   time_range: str, deadline_type: str | None,
                                   incomplete_only: bool, offset: int, limit: int):
    from_clause, conditions, done = _overview_query(
        scope, now, time_range, deadline_type, incomplete_only)
    completion = academic_deadline_completion
    status = case(
        (done, "done"),
        (academic_deadline.c.deadline <= now, "missed"),
        (academic_deadline.c.status == "reminded", "reminded"),
        else_="pending",
    )
    stmt = (
        select(
            academic_deadline.c.id.label("deadline_id"),
            academic_deadline.c.student_id,
            sys_user.c.real_name.label("student_name"),
            academic_deadline.c.deadline_type,
            academic_deadline.c.title,
            academic_deadline.c.deadline,
            status.label("status"),
            completion.c.done_time,
        )
        .select_from(from_clause)
        .where(*conditions)
        .order_by(academic_deadline.c.deadline.asc(), academic_deadline.c.id.asc())
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def list_general_deadlines(db: Session, *, deadline_type: str | None):
    stmt = select(
        academic_deadline.c.id.label("deadline_id"),
        academic_deadline.c.deadline_type,
        academic_deadline.c.title,
        academic_deadline.c.deadline,
        academic_deadline.c.status,
    ).where(academic_deadline.c.student_id.is_(None))
    if deadline_type is not None:
        stmt = stmt.where(academic_deadline.c.deadline_type == deadline_type)
    stmt = stmt.order_by(academic_deadline.c.deadline.asc(), academic_deadline.c.id.asc())
    return db.execute(stmt).mappings().all()


def list_visible_active_students(db: Session, *, scope):
    stmt = (
        select(
            student_info.c.id.label("student_id"),
            sys_user.c.real_name.label("student_name"),
        )
        .select_from(
            student_info.outerjoin(sys_user, sys_user.c.id == student_info.c.user_id)
        )
        .where(student_info.c.status == "active")
    )
    if scope is not None:
        stmt = stmt.where(student_info.c.id.in_(scope))
    stmt = stmt.order_by(student_info.c.id.asc())
    return db.execute(stmt).mappings().all()


def list_done_completions(db: Session, *, deadline_ids: list[int],
                          student_ids: list[int]):
    if not deadline_ids or not student_ids:
        return []
    return db.execute(
        select(
            academic_deadline_completion.c.deadline_id,
            academic_deadline_completion.c.student_id,
        ).where(
            academic_deadline_completion.c.deadline_id.in_(deadline_ids),
            academic_deadline_completion.c.student_id.in_(student_ids),
            academic_deadline_completion.c.done == 1,
        )
    ).all()


def insert_deadline(db: Session, values: dict) -> int:
    from app.core import audit

    result = audit.insert_row(db, academic_deadline, values)
    return int(result.inserted_primary_key[0])


def update_deadline(db: Session, deadline_id: int, values: dict) -> None:
    from app.core import audit

    audit.update_rows(db, academic_deadline,
                      academic_deadline.c.id == deadline_id, values)


def get_completion(db: Session, deadline_id: int, student_id: int):
    return db.execute(
        select(academic_deadline_completion).where(
            academic_deadline_completion.c.deadline_id == deadline_id,
            academic_deadline_completion.c.student_id == student_id,
        )
    ).mappings().one_or_none()


def insert_completion(db: Session, values: dict) -> int:
    from app.core import audit

    result = audit.insert_row(db, academic_deadline_completion, values)
    return int(result.inserted_primary_key[0])


def update_completion(db: Session, completion_id: int, values: dict) -> None:
    from app.core import audit

    audit.update_rows(db, academic_deadline_completion,
                      academic_deadline_completion.c.id == completion_id, values)


def reminder_sent(db: Session, deadline_id: int, student_id: int, days_before: int) -> bool:
    row = db.execute(
        select(academic_deadline_reminder.c.id).where(
            academic_deadline_reminder.c.deadline_id == deadline_id,
            academic_deadline_reminder.c.student_id == student_id,
            academic_deadline_reminder.c.days_before == days_before,
        )
    ).first()
    return row is not None


def insert_reminder(db: Session, values: dict) -> int:
    from app.core import audit

    result = audit.insert_row(db, academic_deadline_reminder, values)
    return int(result.inserted_primary_key[0])
