from __future__ import annotations

import contextvars
import hashlib
import hmac
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping

from fastapi import Request
from sqlalchemy import delete, event, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.sql import TableClause

from app.core.config import get_settings
from app.db.session import get_engine
from app.modules.audit.models import audit_change, audit_log

logger = logging.getLogger(__name__)
_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
_RETENTION_DAYS = 365

# Never store these field names or values. The document requires that searching
# the audit log for password/token terms returns nothing.
_OMIT_FIELDS = {
    "password",
    "password_hash",
    "old_password",
    "new_password",
    "token",
    "access_token",
    "chat_token",
    "service_token",
}

# Keep the field name so an operator can see that a sensitive value changed,
# but redact the value itself.
_REDACT_VALUE_FIELDS = {
    "raw_content",
    "interaction_content",
    "weekly_summary",
    "trigger_reason",
    "follow_record",
    "content",
    "detail",
    "solution",
    "reason",
    "approval_comment",
    "review_comment",
    "description",
    "remark",
    "next_plan",
    "key_progress",
    "risks",
    "parse_result",
    "parse_error",
    "background_info",
    "contact_info",
}

_REDACT_TABLES = {
    "student_psych_record",
    "student_psych_profile",
    "student_psych_alert",
    "student_score",
    "student_feedback_ticket",
    "customer_source",
    "customer_profile",
    "chat_message",
}

# Owner references carry no personal content. Keep their values in the change
# log so handover actions can be traced to the old and new assignee.
_REDACT_EXEMPT_FIELDS = {"assignee_id", "teacher_id"}


@dataclass
class RequestAudit:
    request_id: str
    method: str
    path: str
    source_ip: str | None
    started: float = field(default_factory=time.monotonic)
    operation_id: str | None = None
    action: str | None = None
    actor_kind: str = "visitor"
    actor_user_id: int | None = None
    actor_key: str | None = None
    chat_session_id: str | None = None
    object_type: str | None = None
    object_id: str | None = None
    result: str = "success"
    error_code: str | None = None
    force: bool = False
    engine: Engine | None = None
    changes: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _SessionAudit:
    depth: int = 0
    savepoints: list[int] = field(default_factory=list)
    changes: list[dict[str, Any]] = field(default_factory=list)


_current: contextvars.ContextVar[RequestAudit | None] = contextvars.ContextVar(
    "request_audit", default=None
)
_SESSION_KEY = "audit_pending_changes"


def _session_audit(session: Session) -> _SessionAudit:
    state = session.info.get(_SESSION_KEY)
    if state is None:
        state = _SessionAudit()
        session.info[_SESSION_KEY] = state
    return state


@event.listens_for(Session, "after_begin")
def _after_begin(session: Session, transaction, _connection) -> None:
    state = _session_audit(session)
    state.depth += 1
    if transaction.nested:
        state.savepoints.append(len(state.changes))


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    state = _session_audit(session)
    if state.depth <= 1:
        context = _current.get()
        if context is not None:
            context.changes.extend(state.changes)
        state.changes.clear()


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    state = _session_audit(session)
    if state.depth > 1 and state.savepoints:
        del state.changes[state.savepoints[-1]:]
    else:
        state.changes.clear()


@event.listens_for(Session, "after_transaction_end")
def _after_transaction_end(session: Session, transaction) -> None:
    state = _session_audit(session)
    if transaction.nested and state.savepoints:
        state.savepoints.pop()
    if state.depth:
        state.depth -= 1


def begin_request(request: Request) -> None:
    supplied = request.headers.get("X-Request-ID", "")
    request_id = supplied if _REQUEST_ID.fullmatch(supplied) else uuid.uuid4().hex
    peer = request.client.host if request.client else None
    real_ip = (request.headers.get("X-Real-IP") or "").strip()
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",", 1)[0].strip()
    source_ip = real_ip or forwarded
    if not source_ip or peer in {"127.0.0.1", "::1", "testclient"}:
        source_ip = peer
    _current.set(
        RequestAudit(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            source_ip=source_ip or None,
        )
    )
    request.state.audit_request_id = request_id


def current_request_id() -> str | None:
    context = _current.get()
    return context.request_id if context else None


def bind_engine(engine: Engine) -> None:
    context = _current.get()
    if context is not None:
        context.engine = engine


def set_actor(user: Any, kind: str = "user") -> None:
    context = _current.get()
    if context is None:
        return
    context.actor_kind = kind
    context.actor_user_id = int(user.id)
    context.actor_key = None


def set_actor_id(user_id: int | None, kind: str = "user") -> None:
    context = _current.get()
    if context is None:
        return
    context.actor_kind = kind
    context.actor_user_id = int(user_id) if user_id is not None else None
    context.actor_key = None


def set_visitor(chat_session_id: str | None = None) -> None:
    context = _current.get()
    if context is None:
        return
    context.actor_kind = "visitor"
    context.actor_user_id = None
    context.actor_key = None
    if chat_session_id:
        context.chat_session_id = chat_session_id


def set_login_attempt(username: str, user: Any | None = None) -> None:
    context = _current.get()
    if context is None:
        return
    context.force = True
    context.action = "login"
    if user is not None:
        set_actor(user)
        return
    context.actor_kind = "anonymous"
    context.actor_user_id = None
    digest = hmac.new(
        (get_settings().jwt_secret or "audit-login").encode(),
        (username or "").strip().casefold().encode(),
        hashlib.sha256,
    ).hexdigest()
    context.actor_key = f"username:{digest[:32]}"


def set_chat_session(session_id: str | None) -> None:
    context = _current.get()
    if context is not None and session_id:
        context.chat_session_id = session_id


def mark_failure(code: str) -> None:
    context = _current.get()
    if context is not None:
        if context.result == "success":
            context.result = "failed"
            context.error_code = code
        elif context.error_code is None:
            context.error_code = code


def record_read(
    object_type: str, object_id: Any | None = None, *, action: str = "view"
) -> None:
    context = _current.get()
    if context is None:
        return
    context.force = True
    context.action = action
    context.object_type = object_type
    context.object_id = _text(object_id)


def record_event(
    db: Session,
    object_type: str,
    object_id: Any | None,
    *,
    action: str,
    values: Mapping[str, Any],
) -> None:
    """Attach a compact structured event to the current audit record."""
    context = _current.get()
    if context is None:
        return
    object_key = _text(object_id)
    context.force = True
    context.action = action
    context.object_type = object_type
    context.object_id = object_key
    for name, value in values.items():
        _append_change(
            db,
            object_type,
            object_key,
            "reset",
            name,
            None,
            value,
        )


def _text(value: Any | None) -> str | None:
    return None if value is None else str(value)


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_value(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _is_redacted(table_name: str, field_name: str) -> bool:
    if field_name in _REDACT_EXEMPT_FIELDS:
        return False
    return table_name in _REDACT_TABLES or field_name in _REDACT_VALUE_FIELDS


def _row_id(table: TableClause, row: Mapping[str, Any]) -> str | None:
    if "id" in row:
        return _text(row["id"])
    for key in ("file_key", "session_id"):
        if key in row:
            return _text(row[key])
    primary_keys = [column.name for column in table.primary_key.columns]
    if len(primary_keys) == 1:
        return _text(row.get(primary_keys[0]))
    return None


def _append_change(
    session: Session,
    table_name: str,
    object_id: str | None,
    row_action: str,
    field_name: str,
    old_value: Any,
    new_value: Any,
) -> None:
    context = _current.get()
    if context is None or field_name in _OMIT_FIELDS:
        return
    redacted = _is_redacted(table_name, field_name)
    _session_audit(session).changes.append(
        {
            "object_type": table_name,
            "object_id": object_id,
            "row_action": row_action,
            "field_name": field_name,
            "old_value": None if redacted else _json_value(old_value),
            "new_value": None if redacted else _json_value(new_value),
            "value_redacted": 1 if redacted else 0,
        }
    )


def _record_insert(
    session: Session,
    table: TableClause,
    object_id: Any,
    values: Mapping[str, Any],
) -> None:
    object_key = _text(object_id)
    for name, value in values.items():
        _append_change(session, table.name, object_key, "create", name, None, value)


def _record_update(
    session: Session,
    table: TableClause,
    object_id: Any,
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> None:
    object_key = _text(object_id)
    for name in after:
        if name in _OMIT_FIELDS:
            continue
        before_value = before.get(name)
        after_value = after.get(name)
        if before_value == after_value:
            continue
        _append_change(
            session, table.name, object_key, "update", name, before_value, after_value
        )


def _fetch_rows(db: Session, table: TableClause, condition) -> list[Mapping[str, Any]]:
    return db.execute(select(table).where(condition)).mappings().all()


def insert_row(db: Session, table: TableClause, values: dict[str, Any]):
    result = db.execute(insert(table).values(**values))
    object_id = result.inserted_primary_key[0] if result.inserted_primary_key else None
    _record_insert(db, table, object_id, values)
    return result


def update_rows(db: Session, table: TableClause, condition, values: dict[str, Any]):
    before_rows = _fetch_rows(db, table, condition)
    result = db.execute(update(table).where(condition).values(**values))
    if not before_rows or not result.rowcount:
        return result
    ids = [row["id"] for row in before_rows if "id" in row]
    if ids:
        after_rows = _fetch_rows(db, table, table.c.id.in_(ids))
        after_by_id = {row["id"]: row for row in after_rows}
    else:
        after_by_id = {}
    for before in before_rows:
        after = after_by_id.get(before.get("id"), before)
        _record_update(db, table, _row_id(table, before), before, after)
    return result


def _derive_action(context: RequestAudit) -> str:
    if context.action:
        return context.action
    path = context.path
    if path.endswith("/login"):
        return "login"
    if path.endswith("/logout"):
        return "logout"
    if path.endswith("/change-password"):
        return "change_password"
    if context.method == "PATCH":
        return "update"
    if context.method == "DELETE":
        return "delete"
    if context.method == "POST":
        return "query" if "/query/" in path else "create"
    return "view"


def _finish_context(context: RequestAudit | None) -> None:
    if context is None:
        return
    should_log = context.force or bool(context.changes) or context.method in _WRITE_METHODS
    if not should_log:
        return
    if context.object_type is None and context.changes:
        context.object_type = context.changes[0]["object_type"]
        context.object_id = context.changes[0]["object_id"]
    operation_id = context.operation_id or f"{context.method.lower()} {context.path}"
    engine = context.engine or get_engine()
    now = datetime.now(_CST).replace(tzinfo=None, microsecond=0)
    try:
        with Session(engine) as session:
            result = session.execute(
                insert(audit_log).values(
                    request_id=context.request_id,
                    operation_id=operation_id,
                    action=_derive_action(context),
                    actor_kind=context.actor_kind,
                    actor_user_id=context.actor_user_id,
                    actor_key=context.actor_key,
                    chat_session_id=context.chat_session_id,
                    source_ip=context.source_ip,
                    http_method=context.method,
                    path=context.path,
                    object_type=context.object_type,
                    object_id=context.object_id,
                    result=context.result,
                    error_code=context.error_code,
                    duration_ms=int((time.monotonic() - context.started) * 1000),
                    create_time=now,
                )
            )
            audit_id = int(result.inserted_primary_key[0])
            if context.changes:
                session.execute(
                    insert(audit_change),
                    [{**change, "audit_id": audit_id} for change in context.changes],
                )
            session.commit()
    except Exception:
        logger.exception("audit log write failed for request %s", context.request_id)


def finish_request(operation_id: str | None = None) -> None:
    context = _current.get()
    if context is None:
        return
    if operation_id:
        context.operation_id = operation_id
    try:
        _finish_context(context)
    finally:
        _current.set(None)


def cleanup_expired() -> int:
    cutoff = datetime.now(_CST).replace(tzinfo=None) - timedelta(days=_RETENTION_DAYS)
    removed = 0
    try:
        with Session(get_engine()) as session:
            while True:
                ids = session.scalars(
                    select(audit_log.c.id).where(audit_log.c.create_time < cutoff).limit(500)
                ).all()
                if not ids:
                    break
                session.execute(delete(audit_change).where(audit_change.c.audit_id.in_(ids)))
                session.execute(delete(audit_log).where(audit_log.c.id.in_(ids)))
                session.commit()
                removed += len(ids)
    except Exception:
        logger.exception("audit log cleanup failed")
    return removed
