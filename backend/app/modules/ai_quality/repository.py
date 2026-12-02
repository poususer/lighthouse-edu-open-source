from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.modules.ai_quality.models import (
    ai_action_metric,
    ai_answer_feedback,
)


def insert_feedback(db: Session, values: dict[str, Any]) -> int:
    result = db.execute(ai_answer_feedback.insert().values(**values))
    return int(result.inserted_primary_key[0])


def find_feedback(db: Session, feedback_id: int):
    return db.execute(
        select(ai_answer_feedback).where(ai_answer_feedback.c.id == feedback_id)
    ).mappings().one_or_none()


def list_feedback(
    db: Session,
    *,
    status: str | None,
    channel: str | None,
    limit: int,
):
    conditions = []
    if status:
        conditions.append(ai_answer_feedback.c.status == status)
    if channel:
        conditions.append(ai_answer_feedback.c.channel == channel)
    total = db.scalar(
        select(func.count())
        .select_from(ai_answer_feedback)
        .where(*conditions)
    ) or 0
    rows = db.execute(
        select(ai_answer_feedback)
        .where(*conditions)
        .order_by(
            ai_answer_feedback.c.create_time.desc(),
            ai_answer_feedback.c.id.desc(),
        )
        .limit(limit)
    ).mappings().all()
    return rows, int(total)


def update_feedback(
    db: Session,
    feedback_id: int,
    *,
    status: str,
    resolution_note: str | None,
    now: datetime,
) -> int:
    result = db.execute(
        update(ai_answer_feedback)
        .where(ai_answer_feedback.c.id == feedback_id)
        .values(
            status=status,
            resolution_note=resolution_note,
            update_time=now,
        )
    )
    return int(result.rowcount or 0)


def unresolved_count(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(ai_answer_feedback)
            .where(
                ai_answer_feedback.c.status.in_(("open", "reviewed")),
                ai_answer_feedback.c.rating <= 3,
            )
        )
        or 0
    )


def unresolved_hotspots(db: Session, *, limit: int = 10):
    count = func.count(ai_answer_feedback.c.id).label("count")
    last_seen = func.max(ai_answer_feedback.c.create_time).label("last_seen")
    return db.execute(
        select(
            ai_answer_feedback.c.question,
            count,
            last_seen,
        )
        .where(
            ai_answer_feedback.c.status.in_(("open", "reviewed")),
            ai_answer_feedback.c.rating <= 3,
            ai_answer_feedback.c.question.is_not(None),
            ai_answer_feedback.c.question != "",
        )
        .group_by(ai_answer_feedback.c.question)
        .order_by(count.desc(), last_seen.desc())
        .limit(limit)
    ).mappings().all()


def insert_action_metric(db: Session, values: dict[str, Any]) -> None:
    db.execute(ai_action_metric.insert().values(**values))


def action_metrics_since(db: Session, start: datetime):
    return db.execute(
        select(
            ai_action_metric.c.event,
            ai_action_metric.c.outcome,
            ai_action_metric.c.duration_ms,
        ).where(ai_action_metric.c.create_time >= start)
    ).mappings().all()
