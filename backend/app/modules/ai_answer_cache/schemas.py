from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

CacheChannel = Literal["site", "student", "employee"]
LookupStatus = Literal["hit", "miss", "bypass"]


class AnswerCacheLookupRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    channel: CacheChannel
    knowledge_domain: str = Field(min_length=1, max_length=64)


class AnswerCacheCitation(BaseModel):
    title: str
    snippet: str | None = None
    url: str | None = None
    score: float | None = None


class AnswerCacheLookupResponse(BaseModel):
    status: LookupStatus
    cache_key: str | None = None
    normalized_question: str
    answer: str | None = None
    citations: list[AnswerCacheCitation] = Field(default_factory=list)
    expires_at: datetime | None = None
    hit_count: int = 0
    reason: str | None = None


class AnswerCacheStoreRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    channel: CacheChannel
    knowledge_domain: str = Field(min_length=1, max_length=64)
    answer: str = Field(min_length=1, max_length=8000)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    source_metadata: dict[str, Any] = Field(default_factory=dict)


class AnswerCacheStoreResponse(BaseModel):
    stored: bool
    cache_key: str | None = None
    expires_at: datetime | None = None
    reason: str | None = None


class AnswerCacheStatsItem(BaseModel):
    channel: str
    access_scope: str
    knowledge_domain: str
    active_entries: int
    expired_entries: int
    cached_hit_count: int
    lookup_count: int
    hit_count: int
    miss_count: int
    bypass_count: int
    store_count: int
    hit_rate: float


class AnswerCacheStatsResponse(BaseModel):
    entries: list[AnswerCacheStatsItem]
    total_lookup_count: int
    total_hit_count: int
    total_miss_count: int
    total_bypass_count: int
    total_store_count: int
    hit_rate: float


class AnswerCacheEntryDeleteResponse(BaseModel):
    deleted_count: int


class AnswerCacheScopeDeleteResponse(BaseModel):
    deleted_count: int
    channel: CacheChannel
    access_scope: str | None = None
    knowledge_domain: str | None = None
