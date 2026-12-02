from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.ai_action import service
from app.modules.ai_action.schemas import (
    ActionExecuteRequest,
    ActionExecuteResponse,
    ActionPrepareRequest,
    ActionPrepareResponse,
)
from app.modules.auth.schemas import CurrentUser
from app.modules.lead.agent import RequiredActor

router = APIRouter(
    prefix="/api/v1/internal/ai/actions",
    tags=["Internal"],
    route_class=ContractRoute,
)
Database = Annotated[Session, Depends(get_db)]


@router.post(
    "/prepare",
    operation_id="aiPrepareAction",
    response_model=ActionPrepareResponse,
    response_model_exclude_none=True,
)
def prepare_action(
    body: ActionPrepareRequest, db: Database, actor: RequiredActor,
) -> ActionPrepareResponse:
    return service.prepare(db, actor, body)


@router.post(
    "/execute",
    operation_id="aiExecuteAction",
    response_model=ActionExecuteResponse,
    response_model_exclude_none=True,
)
def execute_action(
    body: ActionExecuteRequest, db: Database, actor: RequiredActor,
) -> ActionExecuteResponse:
    return service.execute(db, actor, body.action_token, confirmed=body.confirmed)
