import hmac
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import require_admin
from app.core.errors import AppError, ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.chat import service
from app.modules.chat.schemas import ChatInitRequest, ChatInitResponse, ChatLogRequest, ChatUsage
from app.modules.chat.schemas import (
    ChatQuotaImpactResponse,
    ChatQuotaResetRequest,
    ChatQuotaResetResponse,
)


def require_service_token(x_service_token: str = Header(default="", alias="X-Service-Token")) -> None:
    expected = get_settings().ai_service_token
    if not expected or not hmac.compare_digest(x_service_token, expected):
        raise AppError("UNAUTHORIZED", 401, "服务令牌无效")


internal_router = APIRouter(
    prefix="/api/v1/internal/ai/chat",
    tags=["Internal"],
    dependencies=[Depends(require_service_token)],
)
Database = Annotated[Session, Depends(get_db)]


@internal_router.post("/init", response_model=ChatInitResponse, operation_id="aiChatInit")
def ai_chat_init(request: ChatInitRequest, db: Database) -> ChatInitResponse:
    return service.init_chat(db, request)


@internal_router.post("/log", status_code=204, operation_id="aiChatLog")
def ai_chat_log(request: ChatLogRequest, db: Database) -> Response:
    service.log_chat(db, request)
    return Response(status_code=204)


admin_router = APIRouter(
    prefix="/api/v1/admin/chat",
    tags=["Admin"],
    route_class=ContractRoute,
)


@admin_router.get("/usage", response_model=ChatUsage, operation_id="getChatUsage")
def get_chat_usage(
    db: Database,
    user: Annotated[CurrentUser, Depends(require_admin)],
    on: Annotated[date | None, Query(alias="date")] = None,
) -> ChatUsage:
    return service.chat_usage(db, on)


@admin_router.get(
    "/limits/impact",
    response_model=ChatQuotaImpactResponse,
    operation_id="getChatQuotaImpact",
)
def get_chat_quota_impact(
    db: Database,
    user: Annotated[CurrentUser, Depends(require_admin)],
) -> ChatQuotaImpactResponse:
    return service.chat_quota_impact(db)


@admin_router.post(
    "/limits/reset-all",
    response_model=ChatQuotaResetResponse,
    operation_id="resetAllChatQuotas",
)
def reset_all_chat_quotas(
    request: ChatQuotaResetRequest,
    db: Database,
    user: Annotated[CurrentUser, Depends(require_admin)],
) -> ChatQuotaResetResponse:
    return service.reset_all_chat_quotas(db, request, user)


router = APIRouter()
router.include_router(internal_router)
router.include_router(admin_router)
