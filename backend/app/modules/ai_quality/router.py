from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import require_admin
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.ai_quality import service
from app.modules.ai_quality.schemas import (
    AnswerFeedbackCreateRequest,
    AnswerFeedbackCreateResponse,
    AnswerFeedbackItem,
    AnswerFeedbackListResponse,
    AnswerFeedbackUpdateRequest,
    ConversationQualityMetricsResponse,
    FeedbackStatus,
)
from app.modules.auth.schemas import CurrentUser
from app.modules.lead.agent import OptionalActor

Database = Annotated[Session, Depends(get_db)]
Admin = Annotated[CurrentUser, Depends(require_admin)]

internal_router = APIRouter(
    prefix="/api/v1/internal/ai/quality",
    tags=["Internal"],
)
admin_router = APIRouter(
    prefix="/api/v1/admin/ai/quality",
    tags=["Admin"],
    route_class=ContractRoute,
)


@internal_router.post(
    "/feedback",
    operation_id="submitAnswerFeedback",
    response_model=AnswerFeedbackCreateResponse,
)
def submit_answer_feedback(
    body: AnswerFeedbackCreateRequest,
    db: Database,
    actor: OptionalActor,
) -> AnswerFeedbackCreateResponse:
    return service.record_feedback(db, actor, body)


@admin_router.get(
    "/feedback",
    operation_id="listAnswerFeedback",
    response_model=AnswerFeedbackListResponse,
)
def list_answer_feedback(
    db: Database,
    user: Admin,
    status: FeedbackStatus | None = None,
    channel: Literal["site", "student", "employee"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AnswerFeedbackListResponse:
    return service.list_feedback(
        db,
        status=status,
        channel=channel,
        limit=limit,
    )


@admin_router.patch(
    "/feedback/{feedback_id}",
    operation_id="updateAnswerFeedback",
    response_model=AnswerFeedbackItem,
)
def update_answer_feedback(
    feedback_id: int,
    body: AnswerFeedbackUpdateRequest,
    db: Database,
    user: Admin,
) -> AnswerFeedbackItem:
    return service.update_feedback(
        db,
        feedback_id,
        status=body.status,
        resolution_note=body.resolution_note,
    )


@admin_router.get(
    "/metrics",
    operation_id="getConversationQualityMetrics",
    response_model=ConversationQualityMetricsResponse,
)
def get_conversation_quality_metrics(
    db: Database,
    user: Admin,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> ConversationQualityMetricsResponse:
    return service.metrics(db, days=days)


router = APIRouter()
router.include_router(internal_router)
router.include_router(admin_router)
