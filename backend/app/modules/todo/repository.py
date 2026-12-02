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

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

# 列表按 assignee 走 idx_assignee，再按 status / todo_type 过滤。
todo_item = Table(
    "todo_item",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("assignee_id", BigInteger),
    Column("todo_type", String(32)),
    Column("title", String(255)),
    Column("description", Text),
    Column("related_type", String(64)),
    Column("related_id", BigInteger),
    Column("priority", String(16)),
    Column("status", String(16)),
    Column("due_time", DateTime),
    Column("completed_time", DateTime),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)


def get_todo(db: Session, todo_id: int, *, lock: bool = False):
    stmt = select(todo_item).where(todo_item.c.id == todo_id)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).mappings().one_or_none()


def count_for_user(db: Session, user_id: int, conditions: list) -> int:
    stmt = select(func.count()).select_from(todo_item).where(
        todo_item.c.assignee_id == user_id, *conditions,
    )
    return db.execute(stmt).scalar_one()


_PRIORITY_ORDER = case(
    (todo_item.c.priority == "urgent", 0),
    (todo_item.c.priority == "high", 1),
    (todo_item.c.priority == "medium", 2),
    else_=3,
)

_TODO_SORT = {
    "create_time": todo_item.c.create_time,
    "due_time": todo_item.c.due_time,
}


def list_for_user(
    db: Session, user_id: int, conditions: list, offset: int, limit: int, *,
    pending_first: bool = False, sort=None,
):
    if sort and sort[0] == "priority":
        ordering = [_PRIORITY_ORDER.desc() if sort[1] else _PRIORITY_ORDER.asc()]
    elif sort:
        col = _TODO_SORT[sort[0]]
        ordering = [col.desc() if sort[1] else col.asc()]
    else:
        ordering = [todo_item.c.create_time.desc()]
        if pending_first:
            ordering.insert(0, (todo_item.c.status == "pending").desc())
    ordering.append(todo_item.c.id.desc())
    stmt = (
        select(todo_item)
        .where(todo_item.c.assignee_id == user_id, *conditions)
        .order_by(*ordering)
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def insert_todo(db: Session, values: dict) -> int:
    result = audit.insert_row(db, todo_item, values)
    return int(result.inserted_primary_key[0])


def update_todo(db: Session, todo_id: int, values: dict) -> None:
    audit.update_rows(db, todo_item, todo_item.c.id == todo_id, values)


def open_related(db: Session, related_type: str, related_id: int):
    stmt = (
        select(todo_item)
        .where(
            todo_item.c.related_type == related_type,
            todo_item.c.related_id == related_id,
            todo_item.c.status.in_(("pending", "in_progress")),
        )
        .order_by(todo_item.c.id)
        .with_for_update()
    )
    return db.execute(stmt).mappings().all()


def complete_related(db: Session, related_type: str, related_id: int, now) -> None:
    audit.update_rows(
        db,
        todo_item,
        (
            (todo_item.c.related_type == related_type)
            & (todo_item.c.related_id == related_id)
            & todo_item.c.status.in_(("pending", "in_progress"))
        ),
        {"status": "done", "completed_time": now, "update_time": now},
    )
