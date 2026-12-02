from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

FeedbackStatus = Literal["open", "reviewed", "resolved"]


class AnswerFeedbackCreateRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class AnswerFeedbackCreateResponse(BaseModel):
    feedback_id: int
    queued: bool
    message: str


class AnswerFeedbackItem(BaseModel):
    id: int
    channel: str
    rating: int
    comment: str | None = None
    question: str | None = None
    answer: str | None = None
    status: FeedbackStatus
    resolution_note: str | None = None
    create_time: datetime
    update_time: datetime


class AnswerFeedbackListResponse(BaseModel):
    items: list[AnswerFeedbackItem]
    total: int


class AnswerFeedbackUpdateRequest(BaseModel):
    status: FeedbackStatus
    resolution_note: str | None = Field(default=None, max_length=1000)


class ActionMetricSummary(BaseModel):
    attempts: int
    successes: int
    failures: int
    idempotent: int
    success_rate: float
    tool_failure_rate: float
    p95_latency_ms: int


class CacheMetricSummary(BaseModel):
    lookups: int
    hits: int
    misses: int
    bypasses: int
    hit_rate: float


class UnresolvedHotspot(BaseModel):
    question: str
    count: int
    last_seen: datetime


class ConversationQualityMetricsResponse(BaseModel):
    days: int
    actions: ActionMetricSummary
    cache: CacheMetricSummary
    unresolved_count: int
    top_unresolved: list[UnresolvedHotspot]
