from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    select,
    update,
)
from sqlalchemy.orm import Session

from app.core import audit

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

sys_user = Table(
    "sys_user",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("real_name", String(64)),
    Column("user_type", String(16)),
    Column("role_id", BigInteger),
    Column("department", String(128)),
    Column("status", String(16)),
)

sys_role = Table(
    "sys_role",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("role_code", String(32)),
    Column("role_name", String(64)),
)

student_info = Table(
    "student_info",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("user_id", BigInteger),
    Column("student_no", String(32)),
    Column("school", String(128)),
    Column("major", String(128)),
    Column("grade", String(32)),
    Column("abroad_country", String(64)),
    Column("class_teacher_id", BigInteger),
    Column("status", String(16)),
)

chat_session = Table(
    "chat_session",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("session_id", String(64)),
    Column("user_id", BigInteger),
    Column("channel", String(16)),
    Column("visitor_key", String(64)),
    Column("visitor_name", String(64)),
    Column("visitor_contact", String(128)),
    Column("status", String(16)),
    Column("last_message_time", DateTime),
    Column("user_turn_count", Integer, nullable=False, default=0),
    Column("dify_conversation_id", String(128)),
    Column("create_time", DateTime),
    Column("close_time", DateTime),
    UniqueConstraint("dify_conversation_id", name="uk_chat_session_conversation"),
)

chat_message = Table(
    "chat_message",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("session_id", String(64)),
    Column("role", String(16)),
    Column("content", Text),
    Column("intent", String(64)),
    Column("tokens_used", Integer),
    Column("response_time_ms", Integer),
    Column("create_time", DateTime),
)

chat_visitor_daily_quota = Table(
    "chat_visitor_daily_quota",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("visitor_key", String(64), nullable=False),
    Column("quota_date", Date, nullable=False),
    Column("sessions_started", Integer, nullable=False, default=0),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
    UniqueConstraint("visitor_key", "quota_date", name="uk_chat_visitor_quota_day"),
)

chat_daily_usage = Table(
    "chat_daily_usage",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("identity_type", String(16), nullable=False),
    Column("identity_key", String(64), nullable=False),
    Column("channel", String(16), nullable=False),
    Column("quota_date", Date, nullable=False),
    Column("messages_used", Integer, nullable=False, default=0),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
    UniqueConstraint(
        "identity_type",
        "identity_key",
        "quota_date",
        name="uk_chat_daily_identity_day",
    ),
    Index("idx_chat_daily_group_day", "channel", "quota_date"),
)

chat_window_usage = Table(
    "chat_window_usage",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("conversation_id", String(128), nullable=False),
    Column("identity_type", String(16), nullable=False),
    Column("identity_key", String(64), nullable=False),
    Column("channel", String(16), nullable=False),
    Column("quota_date", Date, nullable=False),
    Column("messages_used", Integer, nullable=False, default=0),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
    UniqueConstraint(
        "conversation_id",
        "quota_date",
        name="uk_chat_window_conversation_day",
    ),
    Index(
        "idx_chat_window_identity_day",
        "identity_type",
        "identity_key",
        "quota_date",
    ),
    Index("idx_chat_window_group_day", "channel", "quota_date"),
)


def get_user_with_role(db: Session, user_id: int):
    stmt = (
        select(
            sys_user.c.id,
            sys_user.c.real_name,
            sys_user.c.user_type,
            sys_user.c.department,
            sys_user.c.status,
            sys_role.c.role_code,
            sys_role.c.role_name,
        )
        .select_from(sys_user.outerjoin(sys_role, sys_user.c.role_id == sys_role.c.id))
        .where(sys_user.c.id == user_id)
    )
    return db.execute(stmt).first()


def get_student_profile(db: Session, user_id: int):
    stmt = select(
        student_info.c.student_no,
        student_info.c.school,
        student_info.c.major,
        student_info.c.grade,
        student_info.c.abroad_country,
        student_info.c.class_teacher_id,
        student_info.c.status,
    ).where(student_info.c.user_id == user_id)
    return db.execute(stmt).first()


def get_teacher_name(db: Session, teacher_id: int) -> str | None:
    stmt = select(sys_user.c.real_name).where(sys_user.c.id == teacher_id)
    return db.execute(stmt).scalar_one_or_none()


def find_recent_session(
    db: Session,
    *,
    user_id: int | None,
    visitor_key: str | None,
    since: datetime,
):
    if user_id is None and visitor_key is None:
        return None
    stmt = (
        select(chat_session.c.session_id)
        .where(
            chat_session.c.status == "active",
            chat_session.c.last_message_time.is_not(None),
            chat_session.c.last_message_time >= since,
        )
        .order_by(chat_session.c.last_message_time.desc())
        .limit(1)
    )
    if user_id is not None:
        stmt = stmt.where(chat_session.c.user_id == user_id)
    else:
        stmt = stmt.where(chat_session.c.visitor_key == visitor_key)
    return db.execute(stmt).scalar_one_or_none()


def find_session_by_conversation_id(db: Session, conversation_id: str):
    return db.execute(
        select(
            chat_session.c.id,
            chat_session.c.session_id,
            chat_session.c.user_id,
            chat_session.c.channel,
            chat_session.c.visitor_key,
            chat_session.c.dify_conversation_id,
            chat_session.c.user_turn_count,
        ).where(chat_session.c.dify_conversation_id == conversation_id)
    ).first()


def create_session(
    db: Session,
    *,
    session_id: str,
    user_id: int | None,
    channel: str,
    visitor_key: str | None,
    visitor_name: str | None,
    now: datetime,
    dify_conversation_id: str | None = None,
) -> None:
    audit.insert_row(
        db,
        chat_session,
        dict(
            session_id=session_id,
            user_id=user_id,
            channel=channel,
            visitor_key=visitor_key,
            visitor_name=visitor_name,
            status="active",
            last_message_time=now,
            user_turn_count=0,
            dify_conversation_id=dify_conversation_id,
            create_time=now,
        ),
    )


def create_or_get_conversation_session(
    db: Session,
    *,
    session_id: str,
    user_id: int | None,
    channel: str,
    visitor_key: str | None,
    visitor_name: str | None,
    conversation_id: str,
    now: datetime,
):
    values = dict(
        session_id=session_id,
        user_id=user_id,
        channel=channel,
        visitor_key=visitor_key,
        visitor_name=visitor_name,
        status="active",
        last_message_time=now,
        user_turn_count=0,
        dify_conversation_id=conversation_id,
        create_time=now,
    )
    if db.get_bind().dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert as mysql_insert

        stmt = mysql_insert(chat_session).values(**values)
        stmt = stmt.on_duplicate_key_update(
            session_id=chat_session.c.session_id,
        )
    else:
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        stmt = sqlite_insert(chat_session).values(**values)
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["dify_conversation_id"]
        )
    db.execute(stmt)
    return find_session_by_conversation_id(db, conversation_id)


def get_session(db: Session, session_id: str):
    stmt = select(
        chat_session.c.id,
        chat_session.c.session_id,
        chat_session.c.user_id,
        chat_session.c.channel,
        chat_session.c.visitor_key,
        chat_session.c.dify_conversation_id,
        chat_session.c.user_turn_count,
    ).where(chat_session.c.session_id == session_id)
    return db.execute(stmt).first()


def reserve_visitor_session(
    db: Session,
    *,
    visitor_key: str,
    quota_date,
    limit: int,
) -> bool:
    if db.get_bind().dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert as mysql_insert

        stmt = mysql_insert(chat_visitor_daily_quota).values(
            visitor_key=visitor_key,
            quota_date=quota_date,
            sessions_started=0,
        )
        stmt = stmt.on_duplicate_key_update(visitor_key=stmt.inserted.visitor_key)
    else:
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        stmt = sqlite_insert(chat_visitor_daily_quota).values(
            visitor_key=visitor_key,
            quota_date=quota_date,
            sessions_started=0,
        )
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["visitor_key", "quota_date"]
        )
    db.execute(stmt)
    updated = db.execute(
        update(chat_visitor_daily_quota)
        .where(
            chat_visitor_daily_quota.c.visitor_key == visitor_key,
            chat_visitor_daily_quota.c.quota_date == quota_date,
            chat_visitor_daily_quota.c.sessions_started < limit,
        )
        .values(
            sessions_started=chat_visitor_daily_quota.c.sessions_started + 1,
        )
    )
    return updated.rowcount == 1


def _ensure_usage_row(
    db: Session,
    table: Table,
    *,
    unique_values: dict,
    values: dict,
) -> None:
    payload = {**values, **unique_values, "messages_used": 0}
    if db.get_bind().dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert as mysql_insert

        stmt = mysql_insert(table).values(**payload)
        stmt = stmt.on_duplicate_key_update(
            identity_key=stmt.inserted.identity_key,
        )
    else:
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        stmt = sqlite_insert(table).values(**payload)
        stmt = stmt.on_conflict_do_nothing(
            index_elements=list(unique_values),
        )
    db.execute(stmt)


def reserve_user_turn(
    db: Session,
    *,
    identity_type: str,
    identity_key: str,
    channel: str,
    quota_date,
    conversation_id: str,
    window_limit: int,
    daily_limit: int,
    now: datetime,
) -> str | None:
    daily_unique = {
        "identity_type": identity_type,
        "identity_key": identity_key,
        "quota_date": quota_date,
    }
    window_unique = {
        "conversation_id": conversation_id,
        "quota_date": quota_date,
    }
    _ensure_usage_row(
        db,
        chat_daily_usage,
        unique_values=daily_unique,
        values={
            "channel": channel,
            "create_time": now,
            "update_time": now,
        },
    )
    _ensure_usage_row(
        db,
        chat_window_usage,
        unique_values=window_unique,
        values={
            "identity_type": identity_type,
            "identity_key": identity_key,
            "channel": channel,
            "create_time": now,
            "update_time": now,
        },
    )

    daily_updated = db.execute(
        update(chat_daily_usage)
        .where(
            chat_daily_usage.c.identity_type == identity_type,
            chat_daily_usage.c.identity_key == identity_key,
            chat_daily_usage.c.quota_date == quota_date,
            chat_daily_usage.c.messages_used < daily_limit,
        )
        .values(
            messages_used=chat_daily_usage.c.messages_used + 1,
            update_time=now,
        )
    )
    if daily_updated.rowcount != 1:
        return "daily_turns"

    window_updated = db.execute(
        update(chat_window_usage)
        .where(
            chat_window_usage.c.conversation_id == conversation_id,
            chat_window_usage.c.quota_date == quota_date,
            chat_window_usage.c.messages_used < window_limit,
        )
        .values(
            messages_used=chat_window_usage.c.messages_used + 1,
            update_time=now,
        )
    )
    if window_updated.rowcount != 1:
        return "window_turns"
    return None


def quota_impact(
    db: Session,
    *,
    identity_type: str,
    channel: str,
    quota_date,
) -> tuple[int, int, int]:
    affected_accounts, messages_used = db.execute(
        select(
            func.count(chat_daily_usage.c.id),
            func.coalesce(func.sum(chat_daily_usage.c.messages_used), 0),
        ).where(
            chat_daily_usage.c.identity_type == identity_type,
            chat_daily_usage.c.channel == channel,
            chat_daily_usage.c.quota_date == quota_date,
            chat_daily_usage.c.messages_used > 0,
        )
    ).one()
    reset_windows = db.scalar(
        select(func.count(chat_window_usage.c.id)).where(
            chat_window_usage.c.identity_type == identity_type,
            chat_window_usage.c.channel == channel,
            chat_window_usage.c.quota_date == quota_date,
            chat_window_usage.c.messages_used > 0,
        )
    ) or 0
    return int(affected_accounts), int(reset_windows), int(messages_used)


def reset_quota(
    db: Session,
    *,
    identity_type: str,
    channel: str,
    quota_date,
    now: datetime,
) -> tuple[int, int, int]:
    daily_rows = db.execute(
        select(chat_daily_usage.c.id, chat_daily_usage.c.messages_used)
        .where(
            chat_daily_usage.c.identity_type == identity_type,
            chat_daily_usage.c.channel == channel,
            chat_daily_usage.c.quota_date == quota_date,
            chat_daily_usage.c.messages_used > 0,
        )
        .with_for_update()
    ).mappings().all()
    window_rows = db.execute(
        select(chat_window_usage.c.id)
        .where(
            chat_window_usage.c.identity_type == identity_type,
            chat_window_usage.c.channel == channel,
            chat_window_usage.c.quota_date == quota_date,
            chat_window_usage.c.messages_used > 0,
        )
        .with_for_update()
    ).mappings().all()

    daily_ids = [int(row["id"]) for row in daily_rows]
    window_ids = [int(row["id"]) for row in window_rows]
    messages_used_before = sum(int(row["messages_used"]) for row in daily_rows)
    if daily_ids:
        db.execute(
            update(chat_daily_usage)
            .where(chat_daily_usage.c.id.in_(daily_ids))
            .values(messages_used=0, update_time=now)
        )
    if window_ids:
        db.execute(
            update(chat_window_usage)
            .where(chat_window_usage.c.id.in_(window_ids))
            .values(messages_used=0, update_time=now)
        )
    return len(daily_rows), len(window_rows), messages_used_before


def touch_session(db: Session, session_id: str, now: datetime) -> None:
    audit.update_rows(
        db,
        chat_session,
        chat_session.c.session_id == session_id,
        {"last_message_time": now},
    )


def insert_message(
    db: Session,
    *,
    session_id: str,
    role: str,
    content: str,
    intent: str | None,
    tokens_used: int | None,
    response_time_ms: int | None,
    now: datetime,
) -> None:
    audit.insert_row(
        db,
        chat_message,
        dict(
            session_id=session_id,
            role=role,
            content=content,
            intent=intent,
            tokens_used=tokens_used,
            response_time_ms=response_time_ms,
            create_time=now,
        ),
    )


def recent_messages(db: Session, session_id: str, *, limit: int = 8):
    latest = db.execute(
        select(
            chat_message.c.session_id,
            chat_message.c.role,
            chat_message.c.content,
            chat_message.c.create_time,
        )
        .where(chat_message.c.session_id == session_id)
        .order_by(
            chat_message.c.create_time.desc(),
            chat_message.c.id.desc(),
        )
        .limit(limit)
    ).mappings().all()
    return list(reversed(latest))


def usage_totals(db: Session, *, start: datetime, end: datetime) -> tuple[int, int, int]:
    sessions = db.scalar(
        select(func.count())
        .select_from(chat_session)
        .where(
            chat_session.c.create_time >= start,
            chat_session.c.create_time < end,
        )
    ) or 0
    messages = db.scalar(
        select(func.count())
        .select_from(chat_message)
        .where(
            chat_message.c.create_time >= start,
            chat_message.c.create_time < end,
        )
    ) or 0
    tokens = db.scalar(
        select(func.coalesce(func.sum(chat_message.c.tokens_used), 0)).where(
            chat_message.c.create_time >= start,
            chat_message.c.create_time < end,
        )
    ) or 0
    return int(sessions), int(messages), int(tokens)
