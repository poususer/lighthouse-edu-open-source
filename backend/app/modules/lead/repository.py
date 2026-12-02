from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    case,
    func,
    select,
)
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.admin.repository import sys_role, sys_user

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

# 范围列表走 idx_owner / idx_status；按 owner 列的 IN 子查询走 sys_user PRIMARY。
crm_lead = Table(
    "crm_lead",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("customer_name", String(64)),
    Column("contact_info", String(128)),
    Column("contact_normalized", String(128)),
    Column("chat_session_id", String(64)),
    Column("gender", String(8)),
    Column("age", Integer),
    Column("education_level", String(64)),
    Column("intended_country", String(128)),
    Column("intended_major", String(128)),
    Column("background_info", Text),
    Column("customer_profile_id", BigInteger),
    Column("source_channel", String(64)),
    Column("status", String(16)),
    Column("owner_employee_id", BigInteger),
    Column("student_id", BigInteger),
    Column("pool_since", DateTime),
    Column("last_contact_time", DateTime),
    Column("lost_reason", String(255)),
    Column("remark", Text),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

# 详情与跟进走 idx_lead_id。
crm_follow_up = Table(
    "crm_follow_up",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("lead_id", BigInteger),
    Column("employee_id", BigInteger),
    Column("follow_type", String(16)),
    Column("content", Text),
    Column("next_plan", String(255)),
    Column("create_time", DateTime),
)

customer_profile = Table(
    "customer_profile",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("match_result", String(16)),
    Column("matched_product", String(128)),
    Column("match_score", Numeric(5, 2)),
    Column("match_reason", Text),
    Column("recommended_programs", Text),
    Column("background_info", Text),
)

# JSON 列在 SQLite 与 MySQL 上分别按 TEXT / JSON 存储，统一由服务层序列化。
crm_lead_contract = Table(
    "crm_lead_contract",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("lead_id", BigInteger),
    Column("file_id", String(36)),
    Column("file_name", String(255)),
    Column("attachment_ids", Text),
    Column("note", String(500)),
    Column("submitter_id", BigInteger),
    Column("submit_time", DateTime),
    Column("ai_state", String(16)),
    Column("ai_issues", Text),
    Column("ai_key_facts", Text),
    Column("ai_raw", Text),
    Column("status", String(16)),
    Column("reviewer_id", BigInteger),
    Column("review_time", DateTime),
    Column("review_comment", String(500)),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)


def lock_owner(db: Session, user_id: int):
    stmt = select(
        sys_user.c.id, sys_user.c.user_type, sys_user.c.department, sys_user.c.status
    ).where(sys_user.c.id == user_id).with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def least_loaded_employee(db: Session, terminal: set[str]) -> int | None:
    users, roles = sys_user.c, sys_role.c
    load = select(func.count()).select_from(crm_lead).where(
        crm_lead.c.owner_employee_id == users.id, crm_lead.c.status.not_in(terminal),
    ).correlate(sys_user).scalar_subquery()
    candidates = select(users.id).join(sys_role, roles.id == users.role_id).where(
        users.user_type == "employee", users.status == "normal", roles.status == 1,
        roles.role_code.in_(("employee", "manager", "team_leader")),
        (roles.role_code != "manager") | (users.department != ""),
    )
    return db.scalar(candidates.order_by(load, users.id).limit(1).with_for_update())


def get_lead(db: Session, lead_id: int, *, lock: bool = False):
    stmt = select(crm_lead).where(crm_lead.c.id == lead_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def get_scoped_lead(db: Session, lead_id: int, scope: list, *, lock: bool = False):
    stmt = select(crm_lead).where(crm_lead.c.id == lead_id, *scope)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def find_by_normalized_contact(db: Session, normalized: str) -> int | None:
    stmt = select(crm_lead.c.id).where(crm_lead.c.contact_normalized == normalized)
    return db.execute(stmt).scalar_one_or_none()


_STATUS_ORDER = case(
    (crm_lead.c.status == "new", 0),
    (crm_lead.c.status == "qualified", 1),
    (crm_lead.c.status == "contacting", 2),
    (crm_lead.c.status == "signed", 3),
    else_=4,
)

_LEAD_SORT = {
    "create_time": crm_lead.c.create_time,
    "last_contact_time": crm_lead.c.last_contact_time,
}


def count_leads(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(crm_lead).where(*conditions)
    return db.execute(stmt).scalar_one()


def list_leads(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    if sort and sort[0] == "status":
        primary = _STATUS_ORDER.desc() if sort[1] else _STATUS_ORDER.asc()
    elif sort:
        col = _LEAD_SORT[sort[0]]
        primary = col.desc() if sort[1] else col.asc()
    else:
        primary = _STATUS_ORDER.asc()
    stmt = (
        select(crm_lead)
        .where(*conditions)
        .order_by(primary, crm_lead.c.create_time.desc(), crm_lead.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def insert_lead(db: Session, values: dict) -> int:
    result = audit.insert_row(db, crm_lead, values)
    return int(result.inserted_primary_key[0])


def update_lead(db: Session, lead_id: int, values: dict) -> None:
    audit.update_rows(db, crm_lead, crm_lead.c.id == lead_id, values)


def insert_follow_up(db: Session, values: dict) -> int:
    result = audit.insert_row(db, crm_follow_up, values)
    return int(result.inserted_primary_key[0])


def get_follow_up(db: Session, follow_up_id: int):
    stmt = select(crm_follow_up).where(crm_follow_up.c.id == follow_up_id)
    return db.execute(stmt).mappings().one_or_none()


def list_follow_ups(db: Session, lead_id: int, limit: int):
    stmt = (
        select(crm_follow_up)
        .where(crm_follow_up.c.lead_id == lead_id)
        .order_by(crm_follow_up.c.create_time.desc(), crm_follow_up.c.id.desc())
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def get_profile(db: Session, profile_id: int):
    stmt = select(
        customer_profile.c.match_result,
        customer_profile.c.matched_product,
        customer_profile.c.match_score,
        customer_profile.c.match_reason,
    ).where(customer_profile.c.id == profile_id)
    return db.execute(stmt).mappings().one_or_none()


def get_profile_full(db: Session, profile_id: int):
    stmt = select(customer_profile).where(customer_profile.c.id == profile_id)
    return db.execute(stmt).mappings().one_or_none()


def active_employees(db: Session, limit: int = 200):
    stmt = select(sys_user.c.id, sys_user.c.real_name, sys_user.c.department).where(
        sys_user.c.user_type == "employee", sys_user.c.status == "normal",
    ).order_by(sys_user.c.id).limit(limit)
    return db.execute(stmt).mappings().all()


def insert_contract(db: Session, values: dict) -> int:
    result = audit.insert_row(db, crm_lead_contract, values)
    return int(result.inserted_primary_key[0])


def update_contract(db: Session, contract_id: int, values: dict) -> None:
    audit.update_rows(db, crm_lead_contract, crm_lead_contract.c.id == contract_id, values)


def get_contract(db: Session, lead_id: int, contract_id: int, *, lock: bool = False):
    stmt = select(crm_lead_contract).where(
        crm_lead_contract.c.id == contract_id, crm_lead_contract.c.lead_id == lead_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def list_contracts(db: Session, lead_id: int):
    stmt = select(crm_lead_contract).where(crm_lead_contract.c.lead_id == lead_id).order_by(
        crm_lead_contract.c.submit_time.desc(), crm_lead_contract.c.id.desc())
    return db.execute(stmt).mappings().all()


def list_pending_contracts(db: Session):
    """待人工复核的合同，所有员工共用一条复核队列。"""
    stmt = select(crm_lead_contract, crm_lead.c.customer_name).join(
        crm_lead, crm_lead.c.id == crm_lead_contract.c.lead_id,
    ).where(crm_lead_contract.c.status == "pending").order_by(
        crm_lead_contract.c.submit_time.asc(), crm_lead_contract.c.id.asc())
    return db.execute(stmt).mappings().all()


def student_role_id(db: Session) -> int | None:
    stmt = select(sys_role.c.id).where(sys_role.c.role_code == "student", sys_role.c.status == 1)
    return db.execute(stmt).scalar_one_or_none()


def username_exists(db: Session, username: str) -> bool:
    stmt = select(sys_user.c.id).where(sys_user.c.username == username)
    return db.execute(stmt).scalar_one_or_none() is not None


def find_student_by_contact(db: Session, normalized: str) -> int | None:
    contact = func.replace(func.replace(func.coalesce(sys_user.c.contact_info, ""), " ", ""), "-", "")
    stmt = select(sys_user.c.id).where(
        sys_user.c.user_type == "student", contact == normalized,
    ).limit(1)
    return db.execute(stmt).scalar_one_or_none()


def insert_user(db: Session, values: dict) -> int:
    result = audit.insert_row(db, sys_user, values)
    return int(result.inserted_primary_key[0])


def insert_student_info(db: Session, values: dict) -> int:
    from app.modules.student_service.repository import student_info
    result = audit.insert_row(db, student_info, values)
    return int(result.inserted_primary_key[0])
