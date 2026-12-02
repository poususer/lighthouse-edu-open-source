from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Column,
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

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

notification_log = Table(
    "notification_log",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("user_id", BigInteger, nullable=False),
    Column("notification_type", String(64), nullable=False),
    Column("related_type", String(64)),
    Column("related_id", BigInteger),
    Column("title", String(255), nullable=False),
    Column("content", Text, nullable=False),
    Column("channel", String(16), nullable=False),
    Column("status", String(16), nullable=False),
    Column("error_message", Text),
    Column("create_time", DateTime, nullable=False),
    Column("read_time", DateTime),
)


def insert_notification(
    db: Session,
    *,
    user_id: int,
    notification_type: str,
    title: str,
    content: str,
    related_type: str | None,
    related_id: int | None,
    now: datetime,
) -> int:
    result = audit.insert_row(
        db,
        notification_log,
        dict(
            user_id=user_id,
            notification_type=notification_type,
            related_type=related_type,
            related_id=related_id,
            title=title,
            content=content,
            channel="system",
            status="sent",
            create_time=now,
        ),
    )
    return int(result.inserted_primary_key[0])


def count_for_user(db: Session, user_id: int, *, unread_only: bool) -> int:
    stmt = select(func.count()).select_from(notification_log).where(
        notification_log.c.user_id == user_id
    )
    if unread_only:
        stmt = stmt.where(notification_log.c.read_time.is_(None))
    return int(db.execute(stmt).scalar_one())


def list_for_user(
    db: Session,
    user_id: int,
    *,
    unread_only: bool,
    offset: int,
    limit: int,
    sort=None,
):
    stmt = select(notification_log).where(notification_log.c.user_id == user_id)
    if unread_only:
        stmt = stmt.where(notification_log.c.read_time.is_(None))
    desc = sort[1] if sort else True
    stmt = (
        stmt.order_by(
            (notification_log.c.create_time.desc() if desc
             else notification_log.c.create_time.asc()),
            notification_log.c.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def get_by_id(db: Session, notification_id: int):
    stmt = select(notification_log).where(notification_log.c.id == notification_id)
    return db.execute(stmt).mappings().one_or_none()


def mark_read(db: Session, notification_id: int, now: datetime) -> bool:
    result = audit.update_rows(
        db,
        notification_log,
        (
            (notification_log.c.id == notification_id)
            & notification_log.c.read_time.is_(None)
        ),
        {"read_time": now},
    )
    return result.rowcount == 1
