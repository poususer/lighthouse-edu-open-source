from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AuditChange(BaseModel):
    object_type: str
    object_id: str | None = None
    row_action: str
    field_name: str
    old_value: Any | None = None
    new_value: Any | None = None
    value_redacted: bool


class AuditLog(BaseModel):
    id: int
    request_id: str
    operation_id: str
    action: str
    actor_kind: str
    actor_user_id: int | None = None
    actor_key: str | None = None
    chat_session_id: str | None = None
    source_ip: str | None = None
    http_method: str
    path: str
    object_type: str | None = None
    object_id: str | None = None
    result: str
    error_code: str | None = None
    duration_ms: int
    create_time: datetime
    changes: list[AuditChange] = Field(default_factory=list)


class AuditLogPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[AuditLog]
