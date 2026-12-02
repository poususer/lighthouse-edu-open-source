from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.feedback import service
from app.modules.feedback.schemas import (
    FeedbackCreateRequest,
    FeedbackResolveRequest,
    FeedbackTicket,
    FeedbackTicketPage,
    FeedbackUpdateRequest,
    SatisfactionRequest,
    TicketStatus,
)
from app.modules.student_service.agent import require_agent

router = APIRouter()
public = APIRouter(prefix="/api/v1", tags=["Student"], route_class=ContractRoute)
internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]
AgentUser = Annotated[CurrentUser, Depends(require_agent)]


@public.post("/feedback-tickets", operation_id="createFeedbackTicket", status_code=201,
             response_model=FeedbackTicket, response_model_exclude_none=True)
def create_feedback_ticket(
    body: FeedbackCreateRequest, db: Database, user: Authenticated,
) -> FeedbackTicket:
    return service.create_ticket(db, user, body)


@public.get("/feedback-tickets", operation_id="listFeedbackTickets",
            response_model=FeedbackTicketPage, response_model_exclude_none=True)
def list_feedback_tickets(
    db: Database,
    user: Authenticated,
    status: TicketStatus | None = None,
    category: str | None = None,
    assignee_id: int | None = None,
    student_id: int | None = None,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> FeedbackTicketPage:
    return service.list_tickets(
        db, user, status=status, category=category, assignee_id=assignee_id,
        student_id=student_id, sort=sort, page=page, page_size=page_size,
    )


@public.get("/feedback-tickets/{ticket_id}", operation_id="getFeedbackTicket",
            response_model=FeedbackTicket, response_model_exclude_none=True)
def get_feedback_ticket(
    ticket_id: int, db: Database, user: Authenticated,
) -> FeedbackTicket:
    return service.get_ticket(db, user, ticket_id)


@public.patch("/feedback-tickets/{ticket_id}", operation_id="updateFeedbackTicket",
              response_model=FeedbackTicket, response_model_exclude_none=True)
def update_feedback_ticket(
    ticket_id: int, body: FeedbackUpdateRequest, db: Database, user: Authenticated,
) -> FeedbackTicket:
    return service.update_ticket(db, user, ticket_id, body)


@public.post("/feedback-tickets/{ticket_id}/resolve", operation_id="resolveFeedbackTicket",
             response_model=FeedbackTicket, response_model_exclude_none=True)
def resolve_feedback_ticket(
    ticket_id: int, body: FeedbackResolveRequest, db: Database, user: Authenticated,
) -> FeedbackTicket:
    return service.resolve_ticket(db, user, ticket_id, body)


@public.post("/feedback-tickets/{ticket_id}/satisfaction",
             operation_id="rateFeedbackTicket",
             response_model=FeedbackTicket, response_model_exclude_none=True)
def rate_feedback_ticket(
    ticket_id: int, body: SatisfactionRequest, db: Database, user: Authenticated,
) -> FeedbackTicket:
    return service.rate_ticket(db, user, ticket_id, body)


@internal.post("/feedback-tickets", operation_id="aiCreateFeedbackTicket", status_code=201,
               response_model=FeedbackTicket, response_model_exclude_none=True)
def ai_create_feedback_ticket(
    body: FeedbackCreateRequest, db: Database, user: AgentUser,
) -> FeedbackTicket:
    return service.create_ticket(db, user, body)


@internal.get("/feedback-tickets", operation_id="aiListFeedbackTickets",
              response_model=FeedbackTicketPage, response_model_exclude_none=True)
def ai_list_feedback_tickets(
    db: Database, user: AgentUser, status: str | None = None,
) -> FeedbackTicketPage:
    return service.list_tickets(
        db, user, status=status, category=None, assignee_id=None,
        student_id=None, page=1, page_size=200,
    )


@internal.patch("/feedback-tickets/{ticket_id}", operation_id="aiUpdateFeedbackTicket",
                response_model=FeedbackTicket, response_model_exclude_none=True)
def ai_update_feedback_ticket(
    ticket_id: int, body: FeedbackUpdateRequest, db: Database, user: AgentUser,
) -> FeedbackTicket:
    return service.update_ticket(db, user, ticket_id, body)


router.include_router(public)
router.include_router(internal)
