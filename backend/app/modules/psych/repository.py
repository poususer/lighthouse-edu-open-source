from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    case,
    func,
    select,
)
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.academic.repository import student_info, sys_user

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

psych_record = Table(
    "student_psych_record",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("emotion_tag", String(64)),
    Column("emotion_score", Integer),
    Column("interaction_content", Text),
    Column("trigger_keywords", JSON),
    Column("record_date", Date, nullable=False),
    Column("create_time", DateTime, nullable=False),
)

psych_profile = Table(
    "student_psych_profile",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("latest_emotion_tag", String(64)),
    Column("emotion_score", Integer),
    Column("last_interaction_time", DateTime),
    Column("risk_level", String(16), nullable=False, server_default="low"),
    Column("weekly_summary", JSON),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
)

psych_alert = Table(
    "student_psych_alert",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("trigger_reason", Text, nullable=False),
    Column("risk_level", String(16), nullable=False),
    Column("status", String(16), nullable=False, server_default="pending"),
    Column("teacher_id", BigInteger),
    Column("follow_record", Text),
    Column("resolved_time", DateTime),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
)

_RISK_ORDER = case(
    (psych_alert.c.risk_level == "high", 0),
    (psych_alert.c.risk_level == "medium", 1),
    else_=2,
)


def get_profile(db: Session, student_id: int, *, lock: bool = False):
    stmt = select(psych_profile).where(psych_profile.c.student_id == student_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def insert_profile(db: Session, values: dict) -> int:
    result = audit.insert_row(db, psych_profile, values)
    return int(result.inserted_primary_key[0])


def update_profile(db: Session, student_id: int, values: dict) -> None:
    audit.update_rows(
        db, psych_profile, psych_profile.c.student_id == student_id, values
    )


def insert_record(db: Session, values: dict) -> int:
    result = audit.insert_row(db, psych_record, values)
    return int(result.inserted_primary_key[0])


def recent_records(db: Session, student_id: int, limit: int = 10):
    stmt = (
        select(psych_record.c.emotion_tag, psych_record.c.emotion_score,
               psych_record.c.record_date, psych_record.c.trigger_keywords)
        .where(psych_record.c.student_id == student_id)
        .order_by(psych_record.c.record_date.desc(), psych_record.c.id.desc())
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def insert_alert(db: Session, values: dict) -> int:
    result = audit.insert_row(db, psych_alert, values)
    return int(result.inserted_primary_key[0])


def get_alert(db: Session, alert_id: int, *, lock: bool = False):
    stmt = select(psych_alert).where(psych_alert.c.id == alert_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def open_alerts_for_transfer(db: Session, student_id: int, teacher_id: int | None):
    stmt = (
        select(psych_alert)
        .where(
            psych_alert.c.student_id == student_id,
            psych_alert.c.status.in_(("pending", "following")),
            psych_alert.c.teacher_id == teacher_id,
        )
        .order_by(psych_alert.c.id)
        .with_for_update()
    )
    return db.execute(stmt).mappings().all()


def list_alerts(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    if sort and sort[0] == "create_time":
        primary = (psych_alert.c.create_time.desc() if sort[1]
                   else psych_alert.c.create_time.asc())
        ordering = [primary]
    else:
        risk = _RISK_ORDER.desc() if sort and sort[1] else _RISK_ORDER.asc()
        ordering = [risk, psych_alert.c.create_time.desc()]
    stmt = (
        select(psych_alert)
        .where(*conditions)
        .order_by(*ordering, psych_alert.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def count_alerts(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(psych_alert).where(*conditions)
    return int(db.execute(stmt).scalar_one())


def update_alert(db: Session, alert_id: int, values: dict) -> None:
    audit.update_rows(db, psych_alert, psych_alert.c.id == alert_id, values)


def open_alerts(db: Session, student_id: int, scope: list):
    stmt = (
        select(psych_alert)
        .where(
            psych_alert.c.student_id == student_id,
            psych_alert.c.status.not_in(("resolved", "dismissed")),
            *scope,
        )
        .order_by(_RISK_ORDER, psych_alert.c.create_time.desc(), psych_alert.c.id.desc())
    )
    return db.execute(stmt).mappings().all()


def user_name(db: Session, user_id: int) -> str | None:
    return db.execute(
        select(sys_user.c.real_name).where(sys_user.c.id == user_id)
    ).scalar_one_or_none()


def department_ids(department: str):
    return select(sys_user.c.id).where(
        sys_user.c.department == department,
        sys_user.c.user_type == "employee",
    )


def class_teacher_id_for(db: Session, student_id: int) -> int | None:
    return db.execute(
        select(student_info.c.class_teacher_id).where(student_info.c.id == student_id)
    ).scalar_one_or_none()
