import math
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.ai_answer_cache import service as cache_service
from app.modules.ai_quality import repository
from app.modules.ai_quality.schemas import (
    ActionMetricSummary,
    AnswerFeedbackCreateRequest,
    AnswerFeedbackCreateResponse,
    AnswerFeedbackItem,
    AnswerFeedbackListResponse,
    CacheMetricSummary,
    ConversationQualityMetricsResponse,
    UnresolvedHotspot,
)
from app.modules.auth.schemas import CurrentUser
from app.modules.chat import repository as chat_repository

_CST = timezone(timedelta(hours=8))
_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.IGNORECASE)
_PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_LONG_NUMBER = re.compile(r"(?<!\d)\d{15,18}(?!\d)")
_TOKEN = re.compile(r"\b(sk-|app-)[A-Za-z0-9_-]{12,}\b", re.IGNORECASE)


def _now() -> datetime:
    return datetime.now(_CST).replace(tzinfo=None, microsecond=0)


def _redact(value: str | None, *, limit: int = 2000) -> str | None:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    text = _TOKEN.sub("[已脱敏凭据]", text)
    text = _EMAIL.sub("[已脱敏邮箱]", text)
    text = _PHONE.sub("[已脱敏手机号]", text)
    text = _LONG_NUMBER.sub("[已脱敏证件号]", text)
    return text[:limit]


def _feedback_item(row) -> AnswerFeedbackItem:
    return AnswerFeedbackItem(
        id=int(row["id"]),
        channel=row["channel"],
        rating=int(row["rating"]),
        comment=row["comment"],
        question=row["question"],
        answer=row["answer"],
        status=row["status"],
        resolution_note=row["resolution_note"],
        create_time=row["create_time"],
        update_time=row["update_time"],
    )


def record_feedback(
    db: Session,
    actor: CurrentUser | None,
    request: AnswerFeedbackCreateRequest,
) -> AnswerFeedbackCreateResponse:
    session = chat_repository.get_session(db, request.session_id)
    if session is None:
        raise AppError("CHAT_SESSION_NOT_FOUND", 404, "聊天会话不存在")
    session_user_id = (
        int(session.user_id) if session.user_id is not None else None
    )
    if actor is None and session_user_id is not None:
        raise AppError("FORBIDDEN", 403, "匿名频道不能评价登录用户会话")
    if actor is not None and session_user_id != int(actor.id):
        raise AppError("FORBIDDEN", 403, "不能评价其他用户的聊天会话")

    messages = chat_repository.recent_messages(db, request.session_id, limit=8)
    user_messages = [
        row for row in messages if row["role"] == "user"
    ]
    assistant_messages = [
        row for row in messages if row["role"] == "assistant"
    ]
    question = (
        user_messages[-1]["content"] if user_messages else None
    )
    if (
        len(user_messages) > 1
        and messages
        and messages[-1]["role"] == "user"
    ):
        question = user_messages[-2]["content"]
    answer = (
        assistant_messages[-1]["content"] if assistant_messages else None
    )
    now = _now()
    queued = request.rating <= 3
    feedback_id = repository.insert_feedback(
        db,
        {
            "session_id": request.session_id,
            "actor_user_id": int(actor.id) if actor is not None else None,
            "channel": session.channel,
            "rating": request.rating,
            "comment": _redact(request.comment, limit=1000),
            "question": _redact(question),
            "answer": _redact(answer),
            "status": "open" if queued else "reviewed",
            "resolution_note": None,
            "create_time": now,
            "update_time": now,
        },
    )
    db.commit()
    return AnswerFeedbackCreateResponse(
        feedback_id=feedback_id,
        queued=queued,
        message=(
            "低分反馈已进入待改进队列，工作人员会查看这条记录。"
            if queued
            else "感谢反馈，已记录这次回答评分。"
        ),
    )


def list_feedback(
    db: Session,
    *,
    status: str | None = None,
    channel: str | None = None,
    limit: int = 50,
) -> AnswerFeedbackListResponse:
    rows, total = repository.list_feedback(
        db,
        status=status,
        channel=channel,
        limit=min(max(limit, 1), 200),
    )
    return AnswerFeedbackListResponse(
        items=[_feedback_item(row) for row in rows],
        total=total,
    )


def update_feedback(
    db: Session,
    feedback_id: int,
    *,
    status: str,
    resolution_note: str | None,
) -> AnswerFeedbackItem:
    if status == "resolved" and not (resolution_note or "").strip():
        raise AppError("INVALID_REQUEST", 400, "解决反馈时必须填写处理说明")
    changed = repository.update_feedback(
        db,
        feedback_id,
        status=status,
        resolution_note=_redact(resolution_note, limit=1000),
        now=_now(),
    )
    if changed == 0:
        raise AppError("FEEDBACK_NOT_FOUND", 404, "反馈记录不存在")
    db.commit()
    row = repository.find_feedback(db, feedback_id)
    return _feedback_item(row)


def _percentile_95(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return int(ordered[index])


def metrics(db: Session, *, days: int = 7) -> ConversationQualityMetricsResponse:
    days = min(max(days, 1), 90)
    start = _now() - timedelta(days=days)
    rows = [
        row
        for row in repository.action_metrics_since(db, start)
        if row["event"] == "execute"
    ]
    successes = sum(row["outcome"] == "success" for row in rows)
    failures = sum(row["outcome"] == "failed" for row in rows)
    idempotent = sum(row["outcome"] == "idempotent" for row in rows)
    attempts = successes + failures + idempotent
    eligible = successes + failures
    cache = cache_service.stats(
        db,
        channel=None,
        access_scope=None,
        knowledge_domain=None,
    )
    unresolved_count = repository.unresolved_count(db)
    hotspots = repository.unresolved_hotspots(db)
    return ConversationQualityMetricsResponse(
        days=days,
        actions=ActionMetricSummary(
            attempts=attempts,
            successes=successes,
            failures=failures,
            idempotent=idempotent,
            success_rate=round(successes / eligible, 4) if eligible else 0.0,
            tool_failure_rate=round(failures / eligible, 4) if eligible else 0.0,
            p95_latency_ms=_percentile_95(
                [int(row["duration_ms"]) for row in rows]
            ),
        ),
        cache=CacheMetricSummary(
            lookups=cache.total_lookup_count,
            hits=cache.total_hit_count,
            misses=cache.total_miss_count,
            bypasses=cache.total_bypass_count,
            hit_rate=cache.hit_rate,
        ),
        unresolved_count=unresolved_count,
        top_unresolved=[
            UnresolvedHotspot(
                question=row["question"],
                count=int(row["count"]),
                last_seen=row["last_seen"],
            )
            for row in hotspots
        ],
    )
