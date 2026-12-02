import hashlib
import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

import jwt
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.chat import repository
from app.modules.chat.schemas import (
    ChatInitRequest,
    ChatInitResponse,
    ChatLogRequest,
    ChatQuotaGroupImpact,
    ChatQuotaImpactResponse,
    ChatQuotaResetRequest,
    ChatQuotaResetResponse,
    ChatUsage,
    ChatUser,
)

logger = logging.getLogger(__name__)

REUSE_WINDOW = timedelta(minutes=30)
SHANGHAI_TZ = timezone(timedelta(hours=8))
CHANNEL_USER_TYPES = {
    "student": {"student"},
    "employee": {"employee", "admin"},
}
QUOTA_GROUPS = {
    "students": ("user", "student"),
    "staff": ("user", "employee"),
    "visitors": ("visitor", "site"),
}


def _now() -> datetime:
    return datetime.now(SHANGHAI_TZ).replace(tzinfo=None, microsecond=0)


def _unauthorized(message: str) -> AppError:
    return AppError("UNAUTHORIZED", 401, message)


def _visitor_hash(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    return hashlib.sha256(raw.strip().encode("utf-8")).hexdigest()


def _limit_error(reason: str, limit: int, message: str) -> AppError:
    return AppError("RATE_LIMITED", 429, message, {"reason": reason, "limit": limit})


def _daily_limit(channel: str) -> int:
    settings = get_settings()
    if channel == "site":
        return settings.chat_visitor_daily_turns
    if channel == "student":
        return settings.chat_student_daily_turns
    return settings.chat_staff_daily_turns


def _session_identity(session) -> tuple[str, str]:
    if session.user_id is not None:
        return "user", str(int(session.user_id))
    if session.visitor_key:
        return "visitor", session.visitor_key
    raise _unauthorized("聊天会话缺少身份标识")


def _matches_request_identity(
    session,
    *,
    user_id: int | None,
    visitor_key: str | None,
    channel: str,
) -> bool:
    return (
        session.channel == channel
        and session.user_id == user_id
        and session.visitor_key == visitor_key
    )


def _bind_audit_context(session_id: str, user) -> None:
    audit.set_chat_session(session_id)
    if user is not None:
        audit.set_actor(user, "ai")
    else:
        audit.set_visitor(session_id)


def decode_chat_token(token: str) -> int:
    """Return the user id from the 30-minute chat token issued by M01.

    Expected claims: sub (user id), purpose="chat", exp. The contract does not
    spell out the claim names; see docs/dify-notes.md for the assumption.
    """
    secret = get_settings().jwt_secret
    if not secret:
        raise _unauthorized("聊天身份令牌校验未配置")
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        raise _unauthorized("聊天身份令牌无效或已过期") from None
    if payload.get("purpose") != "chat":
        raise _unauthorized("聊天身份令牌用途不符")
    try:
        return int(payload["sub"])
    except (TypeError, ValueError):
        raise _unauthorized("聊天身份令牌无效") from None


def _build_context(db: Session, user) -> dict[str, Any]:
    context: dict[str, Any] = {}
    if user.user_type == "student":
        profile = repository.get_student_profile(db, int(user.id))
        if profile is not None:
            for key in ("student_no", "school", "major", "grade", "abroad_country"):
                value = getattr(profile, key)
                if value is not None:
                    context[key] = value
            if profile.class_teacher_id is not None:
                teacher_name = repository.get_teacher_name(db, int(profile.class_teacher_id))
                if teacher_name:
                    context["class_teacher_name"] = teacher_name
    else:
        if user.department:
            context["department"] = user.department
        if user.role_code:
            context["role_code"] = user.role_code
        if user.role_name:
            context["role_name"] = user.role_name
    return context


def init_chat(db: Session, request: ChatInitRequest) -> ChatInitResponse:
    now = _now()
    user = None
    visitor_key = None
    if request.user_token:
        user_id = decode_chat_token(request.user_token)
        user = repository.get_user_with_role(db, user_id)
        if user is None or user.status != "normal":
            raise _unauthorized("聊天身份对应的用户不存在或已停用")
        allowed = CHANNEL_USER_TYPES.get(request.channel)
        if allowed is not None and user.user_type not in allowed:
            raise _unauthorized("聊天身份与入口不匹配")
    elif request.channel != "site":
        raise _unauthorized("缺少聊天身份令牌")
    else:
        visitor_key = _visitor_hash(request.visitor_key)
        if visitor_key is None:
            raise AppError("INVALID_REQUEST", 400, "缺少访客标识")

    user_id = int(user.id) if user is not None else None
    conversation_id = (
        request.dify_conversation_id.strip()
        if request.dify_conversation_id and request.dify_conversation_id.strip()
        else None
    )
    session = None
    if conversation_id:
        session = repository.find_session_by_conversation_id(db, conversation_id)
        if session is not None and not _matches_request_identity(
            session,
            user_id=user_id,
            visitor_key=visitor_key,
            channel=request.channel,
        ):
            raise _unauthorized("聊天会话身份与当前入口不匹配")
    else:
        session_id = repository.find_recent_session(
            db,
            user_id=user_id,
            visitor_key=visitor_key,
            since=now - REUSE_WINDOW,
        )
        if session_id:
            session = repository.get_session(db, session_id)

    context: dict[str, Any] = {"channel": request.channel}
    if request.visitor_name:
        context["visitor_name"] = request.visitor_name
    if user is not None:
        context.update(_build_context(db, user))

    if session is None:
        session_id = str(uuid.uuid4())
        if conversation_id:
            created = repository.create_or_get_conversation_session(
                db,
                session_id=session_id,
                user_id=user_id,
                channel=request.channel,
                visitor_key=visitor_key,
                visitor_name=request.visitor_name,
                conversation_id=conversation_id,
                now=now,
            )
            if created is None or not _matches_request_identity(
                created,
                user_id=user_id,
                visitor_key=visitor_key,
                channel=request.channel,
            ):
                raise _unauthorized("聊天会话身份与当前入口不匹配")
            session = created
            session_id = session.session_id
        else:
            repository.create_session(
                db,
                session_id=session_id,
                user_id=user_id,
                channel=request.channel,
                visitor_key=visitor_key,
                visitor_name=request.visitor_name,
                dify_conversation_id=None,
                now=now,
            )
    else:
        session_id = session.session_id
        if conversation_id:
            repository.touch_session(db, session_id, now)
    _bind_audit_context(session_id, user)
    db.commit()

    response_user = None
    if user is not None:
        response_user = ChatUser(id=int(user.id), real_name=user.real_name, user_type=user.user_type)
    return ChatInitResponse(session_id=session_id, user=response_user, context=context)


def log_chat(db: Session, request: ChatLogRequest) -> None:
    now = _now()
    session = repository.get_session(db, request.session_id)
    if session is None:
        logger.warning("chat log dropped: unknown session %s", request.session_id)
        return
    if request.role == "user":
        settings = get_settings()
        identity_type, identity_key = _session_identity(session)
        daily_limit = _daily_limit(session.channel)
        limit_reason = repository.reserve_user_turn(
            db,
            identity_type=identity_type,
            identity_key=identity_key,
            channel=session.channel,
            quota_date=now.date(),
            conversation_id=(
                session.dify_conversation_id or f"legacy:{request.session_id}"
            ),
            window_limit=settings.chat_window_max_turns,
            daily_limit=daily_limit,
            now=now,
        )
        if limit_reason == "daily_turns":
            db.rollback()
            raise _limit_error(
                "daily_turns",
                daily_limit,
                "今日 AI 咨询额度已用完，请明日 00:00 后再试，或联系管理员统一重置额度",
            )
        if limit_reason == "window_turns":
            db.rollback()
            raise _limit_error(
                "window_turns",
                settings.chat_window_max_turns,
                "当前对话已达到本次上限，请重置对话后继续",
            )
    user_id = session.user_id
    audit.set_chat_session(request.session_id)
    if user_id is None:
        audit.set_visitor(request.session_id)
    else:
        audit.set_actor_id(int(user_id), "ai")
    repository.insert_message(
        db,
        session_id=request.session_id,
        role=request.role,
        content=request.content,
        intent=request.intent,
        tokens_used=request.tokens_used,
        response_time_ms=request.response_time_ms,
        now=now,
    )
    repository.touch_session(db, request.session_id, now)
    db.commit()


def chat_usage(db: Session, on: date | None = None) -> ChatUsage:
    usage_date = on or _now().date()
    start = datetime.combine(usage_date, time.min)
    end = start + timedelta(days=1)
    sessions, messages, tokens = repository.usage_totals(db, start=start, end=end)
    return ChatUsage(date=usage_date, sessions=sessions, messages=messages, tokens_used=tokens)


def chat_quota_impact(db: Session) -> ChatQuotaImpactResponse:
    quota_date = _now().date()
    groups = []
    for group, (identity_type, channel) in QUOTA_GROUPS.items():
        affected, windows, messages = repository.quota_impact(
            db,
            identity_type=identity_type,
            channel=channel,
            quota_date=quota_date,
        )
        groups.append(
            ChatQuotaGroupImpact(
                group=group,
                affected_accounts=affected,
                reset_windows=windows,
                messages_used_before=messages,
            )
        )
    return ChatQuotaImpactResponse(date=quota_date, groups=groups)


def reset_all_chat_quotas(
    db: Session,
    request: ChatQuotaResetRequest,
    actor,
) -> ChatQuotaResetResponse:
    quota_date = _now().date()
    identity_type, channel = QUOTA_GROUPS[request.group]
    affected, windows, messages = repository.reset_quota(
        db,
        identity_type=identity_type,
        channel=channel,
        quota_date=quota_date,
        now=_now(),
    )
    audit.set_actor(actor)
    audit.record_event(
        db,
        "chat_quota_reset",
        f"{request.group}:{quota_date.isoformat()}",
        action="reset_all_chat_quota",
        values={
            "group": request.group,
            "quota_date": quota_date,
            "affected_accounts": affected,
            "reset_windows": windows,
            "messages_used_before": messages,
            "reset_reason": request.reason,
            "result": "success",
        },
    )
    db.commit()
    return ChatQuotaResetResponse(
        quota_date=quota_date,
        group=request.group,
        affected_accounts=affected,
        reset_windows=windows,
        messages_used_before=messages,
    )
