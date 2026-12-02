from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.academic import service
from app.modules.student_service.agent import require_agent
from app.modules.academic.schemas import (
    ApplicationProgress,
    Deadline,
    DeadlineCompleteRequest,
    DeadlineCreateRequest,
    DeadlineOverview,
    DeadlineStatus,
    DeadlineType,
    DeadlineUpdateRequest,
    ProgressCreateRequest,
    ProgressUpdateRequest,
)
from app.modules.auth.schemas import CurrentUser

router = APIRouter()
public = APIRouter(prefix="/api/v1", tags=["Student"], route_class=ContractRoute)
internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]
AgentUser = Annotated[CurrentUser, Depends(require_agent)]


@public.get("/students/me/deadlines", operation_id="listMyDeadlines",
            response_model=list[Deadline], response_model_exclude_none=True)
def list_my_deadlines(
    db: Database, user: Authenticated, status: DeadlineStatus | None = None,
) -> list[Deadline]:
    return service.list_my_deadlines(db, user, status)


@public.get("/students/me/progress", operation_id="listMyProgress",
            response_model=list[ApplicationProgress], response_model_exclude_none=True)
def list_my_progress(db: Database, user: Authenticated) -> list[ApplicationProgress]:
    return service.list_my_progress(db, user)


@public.post("/students/me/progress/{progress_id}/acknowledge",
             operation_id="acknowledgeMyProgress",
             response_model=ApplicationProgress, response_model_exclude_none=True)
def acknowledge_my_progress(
    progress_id: int, db: Database, user: Authenticated,
) -> ApplicationProgress:
    return service.acknowledge_progress(db, user, progress_id)


@public.get("/students/{student_id}/progress", operation_id="listStudentProgress",
            response_model=list[ApplicationProgress], response_model_exclude_none=True)
def list_student_progress(
    student_id: int, db: Database, user: Authenticated,
) -> list[ApplicationProgress]:
    return service.list_student_progress(db, user, student_id)


@public.post("/students/{student_id}/progress", operation_id="createStudentProgress",
             status_code=201, response_model=ApplicationProgress,
             response_model_exclude_none=True)
def create_student_progress(
    student_id: int, body: ProgressCreateRequest, db: Database, user: Authenticated,
) -> ApplicationProgress:
    return service.create_progress(db, user, student_id, body)


@public.patch("/progress/{progress_id}", operation_id="updateStudentProgress",
              response_model=ApplicationProgress, response_model_exclude_none=True)
def update_student_progress(
    progress_id: int, body: ProgressUpdateRequest, db: Database, user: Authenticated,
) -> ApplicationProgress:
    return service.update_progress(db, user, progress_id, body)


@public.get("/students/{student_id}/deadlines", operation_id="listStudentDeadlines",
            response_model=list[Deadline], response_model_exclude_none=True)
def list_student_deadlines(
    student_id: int, db: Database, user: Authenticated,
    status: DeadlineStatus | None = None,
) -> list[Deadline]:
    return service.list_student_deadlines(db, user, student_id, status)


@public.post("/students/{student_id}/deadlines", operation_id="createStudentDeadline",
             status_code=201, response_model=Deadline, response_model_exclude_none=True)
def create_student_deadline(
    student_id: int, body: DeadlineCreateRequest, db: Database, user: Authenticated,
) -> Deadline:
    return service.create_student_deadline(db, user, student_id, body)


@public.post("/deadlines/general", operation_id="createGeneralDeadline",
             status_code=201, response_model=Deadline, response_model_exclude_none=True)
def create_general_deadline(
    body: DeadlineCreateRequest, db: Database, user: Authenticated,
) -> Deadline:
    return service.create_general_deadline(db, user, body)


@public.get("/deadlines/overview", operation_id="getDeadlineOverview",
            response_model=DeadlineOverview, response_model_exclude_none=True)
def get_deadline_overview(
    db: Database,
    user: Authenticated,
    time_range: Literal["overdue", "week", "month", "all"] = "week",
    deadline_type: DeadlineType | None = None,
    incomplete_only: bool = True,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> DeadlineOverview:
    return service.get_deadline_overview(
        db, user,
        time_range=time_range,
        deadline_type=deadline_type,
        incomplete_only=incomplete_only,
        page=page,
        page_size=page_size,
    )


@public.patch("/deadlines/{deadline_id}", operation_id="updateStudentDeadline",
              response_model=Deadline, response_model_exclude_none=True)
def update_student_deadline(
    deadline_id: int, body: DeadlineUpdateRequest, db: Database, user: Authenticated,
) -> Deadline:
    return service.update_deadline(db, user, deadline_id, body)


@public.post("/students/{student_id}/deadlines/{deadline_id}/complete",
             operation_id="completeStudentDeadline",
             response_model=Deadline, response_model_exclude_none=True)
def complete_student_deadline(
    student_id: int, deadline_id: int, db: Database, user: Authenticated,
    body: DeadlineCompleteRequest | None = None,
) -> Deadline:
    return service.complete_deadline(
        db, user, student_id, deadline_id, body or DeadlineCompleteRequest(),
    )


@internal.get("/deadlines", operation_id="aiListDeadlines",
              response_model=list[Deadline], response_model_exclude_none=True)
def ai_list_deadlines(db: Database, user: AgentUser) -> list[Deadline]:
    return service.list_my_deadlines(db, user, None)


@internal.get("/progress", operation_id="aiListProgress",
              response_model=list[ApplicationProgress], response_model_exclude_none=True)
def ai_list_progress(db: Database, user: AgentUser) -> list[ApplicationProgress]:
    return service.list_my_progress(db, user)


router.include_router(public)
router.include_router(internal)
