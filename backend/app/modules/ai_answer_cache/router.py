from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import require_admin
from app.core.errors import AppError, ContractRoute
from app.db.session import get_db
from app.modules.ai_answer_cache import service
from app.modules.ai_answer_cache.schemas import (
    AnswerCacheEntryDeleteResponse,
    AnswerCacheLookupRequest,
    AnswerCacheLookupResponse,
    AnswerCacheScopeDeleteResponse,
    AnswerCacheStatsResponse,
    AnswerCacheStoreRequest,
    AnswerCacheStoreResponse,
    CacheChannel,
)
from app.modules.auth.schemas import CurrentUser
from app.modules.lead.agent import OptionalActor

Database = Annotated[Session, Depends(get_db)]
Admin = Annotated[CurrentUser, Depends(require_admin)]

internal_router = APIRouter(
    prefix="/api/v1/internal/ai/answer-cache",
    tags=["Internal"],
)
admin_router = APIRouter(
    prefix="/api/v1/admin/ai-answer-cache",
    tags=["Admin"],
    route_class=ContractRoute,
)


def _access_scope(actor: CurrentUser | None, channel: CacheChannel) -> str:
    if channel == "site":
        if actor is not None:
            raise AppError("FORBIDDEN", 403, "官网匿名频道不接受登录身份")
        return "anonymous"
    if actor is None:
        raise AppError("UNAUTHORIZED", 401, "该知识频道需要登录身份")
    if channel == "student":
        if actor.user_type != "student":
            raise AppError("FORBIDDEN", 403, "当前账号不能使用学生知识频道")
        return "student"
    if actor.user_type == "student":
        raise AppError("FORBIDDEN", 403, "当前账号不能使用员工知识频道")
    return "admin" if actor.role_code == "admin" else "staff"


@internal_router.post(
    "/lookup",
    operation_id="aiAnswerCacheLookup",
    response_model=AnswerCacheLookupResponse,
    response_model_exclude_none=True,
)
def lookup_answer_cache(
    body: AnswerCacheLookupRequest,
    db: Database,
    actor: OptionalActor,
) -> AnswerCacheLookupResponse:
    return service.lookup(
        db,
        body,
        access_scope=_access_scope(actor, body.channel),
    )


@internal_router.post(
    "/store",
    operation_id="aiAnswerCacheStore",
    response_model=AnswerCacheStoreResponse,
    response_model_exclude_none=True,
)
def store_answer_cache(
    body: AnswerCacheStoreRequest,
    db: Database,
    actor: OptionalActor,
) -> AnswerCacheStoreResponse:
    return service.store(
        db,
        body,
        access_scope=_access_scope(actor, body.channel),
    )


@admin_router.get(
    "/stats",
    operation_id="getAnswerCacheStats",
    response_model=AnswerCacheStatsResponse,
)
def get_answer_cache_stats(
    db: Database,
    user: Admin,
    channel: CacheChannel | None = None,
    access_scope: str | None = None,
    knowledge_domain: str | None = None,
) -> AnswerCacheStatsResponse:
    audit.record_read("ai_answer_cache_stats")
    return service.stats(
        db,
        channel=channel,
        access_scope=access_scope,
        knowledge_domain=knowledge_domain,
    )


@admin_router.delete(
    "/{cache_key}",
    operation_id="invalidateAnswerCacheEntry",
    response_model=AnswerCacheEntryDeleteResponse,
)
def invalidate_answer_cache_entry(
    cache_key: str,
    db: Database,
    user: Admin,
) -> AnswerCacheEntryDeleteResponse:
    if len(cache_key) != 64:
        raise AppError("INVALID_REQUEST", 400, "缓存键格式无效")
    deleted = service.invalidate_entry(db, cache_key)
    return AnswerCacheEntryDeleteResponse(deleted_count=deleted)


@admin_router.delete(
    "",
    operation_id="invalidateAnswerCacheScope",
    response_model=AnswerCacheScopeDeleteResponse,
)
def invalidate_answer_cache_scope(
    db: Database,
    user: Admin,
    channel: Annotated[CacheChannel, Query()],
    access_scope: Literal["anonymous", "student", "staff", "admin"] | None = None,
    knowledge_domain: Annotated[str | None, Query(max_length=64)] = None,
) -> AnswerCacheScopeDeleteResponse:
    return service.invalidate_scope(
        db,
        channel=channel,
        access_scope=access_scope,
        knowledge_domain=knowledge_domain,
    )


router = APIRouter()
router.include_router(internal_router)
router.include_router(admin_router)
