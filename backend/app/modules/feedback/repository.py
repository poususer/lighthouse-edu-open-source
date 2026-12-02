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
    select,
)
from sqlalchemy.orm import Session

from app.core import audit
from app.modules.admin.repository import sys_role, sys_user

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

student_feedback_ticket = Table(
    "student_feedback_ticket",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("ticket_type", String(16), nullable=False),
    Column("category", String(64)),
    Column("title", String(255)),
    Column("content", Text, nullable=False),
    Column("detail", Text),
    Column("status", String(16), nullable=False, server_default="pending"),
    Column("priority", String(16), nullable=False, server_default="medium"),
    Column("assignee_id", BigInteger),
    Column("solution", Text),
    Column("satisfaction", Integer),
    Column("is_notified", Integer, nullable=False, server_default="0"),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
)


def insert_ticket(db: Session, values: dict) -> int:
    result = audit.insert_row(db, student_feedback_ticket, values)
    return int(result.inserted_primary_key[0])


def get_ticket(db: Session, ticket_id: int, *, lock: bool = False):
    stmt = select(student_feedback_ticket).where(student_feedback_ticket.c.id == ticket_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def open_tickets_for_transfer(db: Session, student_id: int, assignee_id: int | None):
    stmt = (
        select(student_feedback_ticket)
        .where(
            student_feedback_ticket.c.student_id == student_id,
            student_feedback_ticket.c.status.in_(("pending", "processing")),
            student_feedback_ticket.c.assignee_id == assignee_id,
        )
        .order_by(student_feedback_ticket.c.id)
        .with_for_update()
    )
    return db.execute(stmt).mappings().all()


_PRIORITY_ORDER = case(
    (student_feedback_ticket.c.priority == "urgent", 0),
    (student_feedback_ticket.c.priority == "high", 1),
    (student_feedback_ticket.c.priority == "medium", 2),
    else_=3,
)


def list_tickets(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    if sort and sort[0] == "priority":
        primary = _PRIORITY_ORDER.desc() if sort[1] else _PRIORITY_ORDER.asc()
    elif sort:
        primary = (student_feedback_ticket.c.create_time.desc() if sort[1]
                   else student_feedback_ticket.c.create_time.asc())
    else:
        primary = student_feedback_ticket.c.create_time.desc()
    stmt = (
        select(student_feedback_ticket)
        .where(*conditions)
        .order_by(primary, student_feedback_ticket.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def count_tickets(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(student_feedback_ticket).where(*conditions)
    return int(db.execute(stmt).scalar_one())


def normal_admin_ids(db: Session) -> list[int]:
    stmt = (
        select(sys_user.c.id)
        .join(sys_role, sys_role.c.id == sys_user.c.role_id)
        .where(
            sys_role.c.role_code == "admin",
            sys_role.c.status == 1,
            sys_user.c.status == "normal",
        )
    )
    return [int(user_id) for user_id in db.execute(stmt).scalars().all()]


def update_ticket(db: Session, ticket_id: int, values: dict) -> None:
    audit.update_rows(
        db, student_feedback_ticket, student_feedback_ticket.c.id == ticket_id, values
    )
