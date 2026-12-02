from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.student_service.agent import require_agent
from app.modules.auth.schemas import CurrentUser
from app.modules.psych import service
from app.modules.psych.schemas import (
    AlertStatus,
    PsychAlert,
    PsychAlertPage,
    PsychAlertUpdateRequest,
    PsychProfile,
    PsychRecordRequest,
    PsychRecordResult,
    RiskLevel,
)

router = APIRouter()
public = APIRouter(prefix="/api/v1", tags=["Student"], route_class=ContractRoute)
internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]
AgentUser = Annotated[CurrentUser, Depends(require_agent)]


@public.get("/psych/alerts", operation_id="listPsychAlerts",
            response_model=PsychAlertPage, response_model_exclude_none=True)
def list_psych_alerts(
    db: Database,
    user: Authenticated,
    status: AlertStatus | None = None,
    risk_level: RiskLevel | None = None,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> PsychAlertPage:
    return service.list_alerts(
        db, user, status=status, risk_level=risk_level, sort=sort,
        page=page, page_size=page_size,
    )


@public.patch("/psych/alerts/{alert_id}", operation_id="updatePsychAlert",
              response_model=PsychAlert, response_model_exclude_none=True)
def update_psych_alert(
    alert_id: int, body: PsychAlertUpdateRequest, db: Database, user: Authenticated,
) -> PsychAlert:
    return service.update_alert(db, user, alert_id, body)


@public.get("/students/{student_id}/psych-profile", operation_id="getPsychProfile",
            response_model=PsychProfile, response_model_exclude_none=True)
def get_psych_profile(
    student_id: int, db: Database, user: Authenticated,
) -> PsychProfile:
    return service.get_profile(db, user, student_id)


@internal.post("/psych/records", operation_id="aiLogPsychRecord", status_code=201,
               response_model=PsychRecordResult, response_model_exclude_none=True)
def ai_log_psych_record(
    body: PsychRecordRequest, db: Database, user: AgentUser,
) -> PsychRecordResult:
    return service.log_record(db, user, body)


router.include_router(public)
router.include_router(internal)
