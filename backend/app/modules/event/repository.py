from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    case,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Session

from app.core import audit

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

# 列表走 idx_status / idx_event_type / idx_start_time。
event_lecture = Table(
    "event_lecture",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("event_name", String(255)),
    Column("event_type", String(16)),
    Column("description", Text),
    Column("start_time", DateTime),
    Column("end_time", DateTime),
    Column("location", String(255)),
    Column("max_participants", Integer),
    Column("current_participants", Integer),
    Column("organizer_id", BigInteger),
    Column("status", String(16)),
    Column("checkin_code", String(32)),
    Column("checkin_enabled", Integer),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

# uk_event_user / uk_event_contact_hash（m001）在数据库侧兜底防重。
event_registration = Table(
    "event_registration",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("event_id", BigInteger),
    Column("user_id", BigInteger),
    Column("customer_name", String(64)),
    Column("contact_info", String(128)),
    Column("contact_hash", String(64)),
    Column("status", String(16)),
    Column("remark", String(255)),
    Column("create_time", DateTime),
)

# contact_normalized 由 m002 生成列维护，业务代码只读不写。
crm_lead = Table(
    "crm_lead",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("customer_name", String(64)),
    Column("contact_info", String(128)),
    Column("contact_normalized", String(128)),
    Column("source_channel", String(64)),
    Column("status", String(16)),
    Column("owner_employee_id", BigInteger),
    Column("pool_since", DateTime),
    Column("last_contact_time", DateTime),
    Column("remark", Text),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

# 学生报名从账号取姓名和联系方式，不建线索。
sys_user = Table(
    "sys_user",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("real_name", String(64)),
    Column("contact_info", String(128)),
)

def get_event(db: Session, event_id: int, *, lock: bool = False):
    stmt = select(event_lecture).where(event_lecture.c.id == event_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


_EVENT_SORT = {
    "start_time": event_lecture.c.start_time,
    "create_time": event_lecture.c.create_time,
}

_REG_STATUS_ORDER = case(
    (event_registration.c.status == "registered", 0),
    (event_registration.c.status == "attended", 1),
    (event_registration.c.status == "no_show", 2),
    else_=3,
)


def count_events(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(event_lecture).where(*conditions)
    return db.execute(stmt).scalar_one()


def list_events(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    col = _EVENT_SORT[sort[0]] if sort else event_lecture.c.start_time
    desc = sort[1] if sort else True
    stmt = (select(event_lecture).where(*conditions)
            .order_by(col.desc() if desc else col.asc(), event_lecture.c.id.desc())
            .offset(offset).limit(limit))
    return db.execute(stmt).mappings().all()


def insert_event(db: Session, values: dict) -> int:
    result = audit.insert_row(db, event_lecture, values)
    return int(result.inserted_primary_key[0])


def update_event(db: Session, event_id: int, values: dict) -> None:
    audit.update_rows(db, event_lecture, event_lecture.c.id == event_id, values)


def try_increment_participants(db: Session, event_id: int) -> bool:
    """原子占位：名额已满时 rowcount 为 0，避免并发超卖。"""
    result = audit.update_rows(
        db,
        event_lecture,
        (
            (event_lecture.c.id == event_id)
            & or_(
                event_lecture.c.max_participants.is_(None),
                event_lecture.c.current_participants < event_lecture.c.max_participants,
            )
        ),
        {"current_participants": event_lecture.c.current_participants + 1},
    )
    return result.rowcount == 1


def decrement_participants(db: Session, event_id: int) -> None:
    audit.update_rows(
        db,
        event_lecture,
        (
            (event_lecture.c.id == event_id)
            & (event_lecture.c.current_participants > 0)
        ),
        {"current_participants": event_lecture.c.current_participants - 1},
    )


def get_registration(db: Session, registration_id: int, *, lock: bool = False):
    stmt = select(event_registration).where(event_registration.c.id == registration_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def find_registration_by_user(db: Session, event_id: int, user_id: int):
    stmt = (select(event_registration.c.id, event_registration.c.status)
            .where(event_registration.c.event_id == event_id,
                   event_registration.c.user_id == user_id).limit(1))
    return db.execute(stmt).mappings().one_or_none()


def get_user_profile(db: Session, user_id: int):
    stmt = select(sys_user.c.real_name, sys_user.c.contact_info).where(
        sys_user.c.id == user_id)
    return db.execute(stmt).mappings().one_or_none()


def find_registration_by_hash(db: Session, event_id: int, contact_hash: str) -> int | None:
    stmt = (select(event_registration.c.id)
            .where(event_registration.c.event_id == event_id,
                   event_registration.c.contact_hash == contact_hash).limit(1))
    return db.execute(stmt).scalar_one_or_none()


# 现场签到时按联系方式找报名；登录用户报名没有 contact_hash，用 contact_info 兜底。
_REGISTRATION_CONTACT_COLUMNS = (
    event_registration.c.id,
    event_registration.c.customer_name,
    event_registration.c.contact_info,
    event_registration.c.status,
)


def get_registration_by_hash(db: Session, event_id: int, contact_hash: str):
    stmt = (select(*_REGISTRATION_CONTACT_COLUMNS)
            .where(event_registration.c.event_id == event_id,
                   event_registration.c.contact_hash == contact_hash).limit(1))
    return db.execute(stmt).mappings().one_or_none()


def list_registration_contacts(db: Session, event_id: int):
    stmt = (select(*_REGISTRATION_CONTACT_COLUMNS)
            .where(event_registration.c.event_id == event_id,
                   event_registration.c.contact_info.is_not(None))
            .order_by(event_registration.c.id.desc()))
    return db.execute(stmt).mappings().all()


def insert_registration(db: Session, values: dict) -> int:
    result = audit.insert_row(db, event_registration, values)
    return int(result.inserted_primary_key[0])


def update_registration(db: Session, registration_id: int, values: dict) -> None:
    audit.update_rows(
        db, event_registration, event_registration.c.id == registration_id, values
    )


def count_registrations(db: Session, event_id: int) -> int:
    stmt = (select(func.count()).select_from(event_registration)
            .where(event_registration.c.event_id == event_id))
    return db.execute(stmt).scalar_one()


def count_attended(db: Session, event_id: int) -> int:
    stmt = (select(func.count()).select_from(event_registration)
            .where(event_registration.c.event_id == event_id,
                   event_registration.c.status == "attended"))
    return db.execute(stmt).scalar_one()


def list_registrations(db: Session, event_id: int, offset: int, limit: int, *, sort=None):
    if sort and sort[0] == "status":
        primary = _REG_STATUS_ORDER.desc() if sort[1] else _REG_STATUS_ORDER.asc()
    elif sort:
        primary = (event_registration.c.create_time.desc() if sort[1]
                   else event_registration.c.create_time.asc())
    else:
        primary = event_registration.c.create_time.desc()
    stmt = (select(event_registration)
            .where(event_registration.c.event_id == event_id)
            .order_by(primary, event_registration.c.id.desc())
            .offset(offset).limit(limit))
    return db.execute(stmt).mappings().all()


def list_registrations_by_user(db: Session, user_id: int):
    stmt = (select(event_registration)
            .where(event_registration.c.user_id == user_id)
            .order_by(event_registration.c.create_time.desc(),
                      event_registration.c.id.desc()))
    return db.execute(stmt).mappings().all()


def find_lead_by_contact(db: Session, normalized: str) -> int | None:
    stmt = select(crm_lead.c.id).where(crm_lead.c.contact_normalized == normalized).limit(1)
    return db.execute(stmt).scalar_one_or_none()


def insert_lead(db: Session, values: dict) -> int:
    result = audit.insert_row(db, crm_lead, values)
    return int(result.inserted_primary_key[0])


def touch_lead(db: Session, normalized: str, now) -> bool:
    result = audit.update_rows(
        db,
        crm_lead,
        crm_lead.c.contact_normalized == normalized,
        {"last_contact_time": now},
    )
    return result.rowcount == 1
