from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatInitRequest(BaseModel):
    channel: Literal["site", "student", "employee"]
    user_token: str | None = None
    visitor_name: str | None = None
    visitor_key: str | None = Field(default=None, max_length=512)
    dify_conversation_id: str | None = Field(default=None, max_length=128)


class ChatUser(BaseModel):
    id: int
    real_name: str
    user_type: str


class ChatInitResponse(BaseModel):
    session_id: str
    user: ChatUser | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class ChatLogRequest(BaseModel):
    session_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    intent: str | None = None
    tokens_used: int | None = None
    response_time_ms: int | None = None


class ChatUsage(BaseModel):
    date: date
    sessions: int
    messages: int
    tokens_used: int


class ChatQuotaGroupImpact(BaseModel):
    group: Literal["students", "staff", "visitors"]
    affected_accounts: int
    reset_windows: int
    messages_used_before: int


class ChatQuotaImpactResponse(BaseModel):
    date: date
    groups: list[ChatQuotaGroupImpact]


class ChatQuotaResetRequest(BaseModel):
    scope: Literal["today"] = "today"
    group: Literal["students", "staff", "visitors"]
    reason: str = Field(default="管理员批量重置当天 AI 限额", min_length=1, max_length=200)


class ChatQuotaResetResponse(BaseModel):
    quota_date: date
    group: Literal["students", "staff", "visitors"]
    affected_accounts: int
    reset_windows: int
    messages_used_before: int
    result: Literal["success"] = "success"
