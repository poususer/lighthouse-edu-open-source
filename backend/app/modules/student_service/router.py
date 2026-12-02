from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.student_service import service
from app.modules.student_service.agent import require_agent
from app.modules.student_service.schemas import (
    LeaveCreateRequest,
    LeaveDecisionRequest,
    LeaveRequest,
    LeaveRequestPage,
    LeaveStatus,
    StudentInfo,
    StudentProfile,
    StudentProfileUpdateRequest,
    StudentTransferRequest,
    StudentTransferResult,
    StudentRosterPage,
)

router = APIRouter()
public = APIRouter(prefix="/api/v1", tags=["Student"], route_class=ContractRoute)
internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]
AgentUser = Annotated[CurrentUser, Depends(require_agent)]


@public.get("/students/me", operation_id="getMyStudentInfo",
            response_model=StudentInfo, response_model_exclude_none=True)
def get_my_student_info(db: Database, user: Authenticated) -> StudentInfo:
    return service.get_my_info(db, user)


@public.get("/students", operation_id="listStudents",
            response_model=StudentRosterPage, response_model_exclude_none=True)
def list_students(
    db: Database,
    user: Authenticated,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> StudentRosterPage:
    return service.list_students(db, user, page=page, page_size=page_size)


@public.get("/students/{student_id}", operation_id="getStudentProfile",
            response_model=StudentProfile)
def get_student_profile(student_id: int, db: Database, user: Authenticated) -> StudentProfile:
    return service.get_student_profile(db, user, student_id)


@public.patch("/students/{student_id}", operation_id="updateStudentProfile",
              response_model=StudentProfile)
def update_student_profile(
    student_id: int, body: StudentProfileUpdateRequest, db: Database, user: Authenticated,
) -> StudentProfile:
    return service.update_student_profile(db, user, student_id, body)


@public.post("/students/{student_id}/transfer", operation_id="transferStudent",
             response_model=StudentTransferResult)
def transfer_student(
    student_id: int, body: StudentTransferRequest, db: Database, user: Authenticated,
) -> StudentTransferResult:
    return service.transfer_student(db, user, student_id, body)


@public.post("/leave-requests", operation_id="createLeaveRequest", status_code=201,
             response_model=LeaveRequest, response_model_exclude_none=True)
def create_leave_request(
    body: LeaveCreateRequest, db: Database, user: Authenticated,
) -> LeaveRequest:
    return service.create_leave(db, user, body)


@public.get("/leave-requests", operation_id="listLeaveRequests",
            response_model=LeaveRequestPage, response_model_exclude_none=True)
def list_leave_requests(
    db: Database,
    user: Authenticated,
    status: LeaveStatus | None = None,
    student_id: int | None = None,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> LeaveRequestPage:
    return service.list_leaves(
        db, user, status=status, student_id=student_id, sort=sort,
        page=page, page_size=page_size,
    )


@public.post("/leave-requests/{request_id}/decision", operation_id="decideLeaveRequest",
             response_model=LeaveRequest, response_model_exclude_none=True)
def decide_leave_request(
    request_id: int, body: LeaveDecisionRequest, db: Database, user: Authenticated,
) -> LeaveRequest:
    return service.decide_leave(db, user, request_id, body)


@internal.post("/leave-requests", operation_id="aiCreateLeaveRequest", status_code=201,
               response_model=LeaveRequest, response_model_exclude_none=True)
def ai_create_leave_request(
    body: LeaveCreateRequest, db: Database, user: AgentUser,
) -> LeaveRequest:
    return service.create_leave(db, user, body)


@internal.get("/leave-requests", operation_id="aiListLeaveRequests",
              response_model=LeaveRequestPage, response_model_exclude_none=True)
def ai_list_leave_requests(
    db: Database, user: AgentUser, status: str | None = None,
) -> LeaveRequestPage:
    return service.list_leaves(
        db, user, status=status, student_id=None, page=1, page_size=200,
    )


@internal.post("/leave-requests/{request_id}/decision", operation_id="aiDecideLeaveRequest",
               response_model=LeaveRequest, response_model_exclude_none=True)
def ai_decide_leave_request(
    request_id: int, body: LeaveDecisionRequest, db: Database, user: AgentUser,
) -> LeaveRequest:
    return service.decide_leave(db, user, request_id, body)


router.include_router(public)
router.include_router(internal)
