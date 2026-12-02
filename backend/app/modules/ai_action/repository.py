from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai_action.models import ai_action_execution

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")


def find_execution(db: Session, idempotency_key: str):
    return db.execute(
        select(ai_action_execution).where(
            ai_action_execution.c.idempotency_key == idempotency_key
        )
    ).mappings().one_or_none()


def insert_execution(db: Session, values: dict) -> None:
    db.execute(ai_action_execution.insert().values(**values))


def latest_for_actor(db: Session, actor_user_id: int, action: str):
    return db.execute(
        select(ai_action_execution)
        .where(
            ai_action_execution.c.actor_user_id == actor_user_id,
            ai_action_execution.c.action == action,
        )
        .order_by(ai_action_execution.c.create_time.desc())
        .limit(1)
    ).mappings().one_or_none()


def next_time() -> datetime:
    return datetime.now(_CST).replace(tzinfo=None, microsecond=0)
