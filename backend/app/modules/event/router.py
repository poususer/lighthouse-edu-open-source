from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_admin, require_roles
from app.core.errors import AppError, ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.course.router import OptionalUser
from app.modules.lead.agent import OptionalActor
from app.modules.event import service
from app.modules.event.schemas import (
    AiRegistrationRequest,
    AiRegistrationResponse,
    Event,
    EventCheckinInfo,
    EventCheckinRequest,
    EventCheckinResult,
    EventCheckinState,
    EventCheckinUpdateRequest,
    EventPage,
    EventStatus,
    EventType,
    EventUpdateRequest,
    EventWriteRequest,
    Registration,
    RegistrationCreateRequest,
    RegistrationPage,
    RegistrationUpdateRequest,
)

router = APIRouter(prefix="/api/v1", route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Admin = Annotated[CurrentUser, Depends(require_admin)]
Staff = Annotated[CurrentUser, Depends(require_roles("employee", "manager", "team_leader", "admin"))]
Student = Annotated[CurrentUser, Depends(require_roles("student"))]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@router.get("/events", operation_id="listEvents", response_model=EventPage,
            response_model_exclude_none=True)
def list_events(
    db: Database,
    status: EventStatus | None = None,
    event_type: EventType | None = None,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> EventPage:
    return service.list_events(db, status=status, event_type=event_type, sort=sort,
                               page=page, page_size=page_size)


@router.get("/events/{event_id}", operation_id="getEvent", response_model=Event,
            response_model_exclude_none=True)
def get_event(event_id: int, db: Database) -> Event:
    return service.get_event(db, event_id)


@router.get("/events/{event_id}/registrations", operation_id="listEventRegistrations",
            response_model=RegistrationPage, response_model_exclude_none=True)
def list_event_registrations(
    event_id: int,
    db: Database,
    user: Staff,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> RegistrationPage:
    return service.list_registrations(db, event_id, page, page_size, sort=sort)


@router.post("/events/{event_id}/registrations", operation_id="registerForEvent",
             status_code=201, response_model=Registration, response_model_exclude_none=True)
def register_for_event(event_id: int, body: RegistrationCreateRequest,
                       db: Database, user: OptionalUser) -> Registration:
    if body.user_id is not None and user is None:
        raise AppError("UNAUTHORIZED", 401, "关联账号需要登录")
    if user is not None:
        if body.user_id is not None and body.user_id != user.id:
            raise AppError("FORBIDDEN", 403, "只能使用本人的账号报名")
        body = body.model_copy(update={"user_id": user.id})
    return service.register_for_event(db, event_id, body, actor=user)


@router.get("/students/me/event-registrations", operation_id="listMyEventRegistrations",
            response_model=list[Registration], response_model_exclude_none=True)
def list_my_event_registrations(db: Database, user: Student) -> list[Registration]:
    return service.list_my_registrations(db, user)


@router.patch("/registrations/{registration_id}", operation_id="updateRegistration",
              response_model=Registration, response_model_exclude_none=True)
def update_registration(registration_id: int, body: RegistrationUpdateRequest,
                        db: Database, user: Authenticated) -> Registration:
    return service.update_registration(db, user, registration_id, body)


@router.get("/events/{event_id}/checkin", operation_id="getEventCheckinInfo",
            response_model=EventCheckinInfo, response_model_exclude_none=True)
def get_event_checkin_info(event_id: int, db: Database,
                           code: str | None = None) -> EventCheckinInfo:
    return service.get_checkin_info(db, event_id, code)


@router.post("/events/{event_id}/checkin", operation_id="checkInEvent",
             response_model=EventCheckinResult, response_model_exclude_none=True)
def check_in_event(event_id: int, body: EventCheckinRequest, request: Request,
                   db: Database) -> EventCheckinResult:
    client_ip = request.client.host if request.client else "unknown"
    return service.check_in(db, event_id, body, client_ip=client_ip)


@router.post("/admin/events", operation_id="createEvent", status_code=201,
             response_model=Event, response_model_exclude_none=True)
def create_event(body: EventWriteRequest, db: Database, user: Admin) -> Event:
    return service.create_event(db, body)


@router.patch("/admin/events/{event_id}", operation_id="updateEvent",
              response_model=Event, response_model_exclude_none=True)
def update_event(event_id: int, body: EventUpdateRequest, db: Database,
                 user: Admin) -> Event:
    return service.update_event(db, event_id, body)


@router.get("/admin/events/{event_id}/checkin", operation_id="getEventCheckin",
            response_model=EventCheckinState, response_model_exclude_none=True)
def get_event_checkin(event_id: int, db: Database, user: Admin) -> EventCheckinState:
    return service.get_checkin_state(db, event_id)


@router.post("/admin/events/{event_id}/checkin", operation_id="updateEventCheckin",
             response_model=EventCheckinState, response_model_exclude_none=True)
def update_event_checkin(event_id: int, body: EventCheckinUpdateRequest,
                         db: Database, user: Admin) -> EventCheckinState:
    return service.update_checkin_state(db, event_id, body)


@router.get("/internal/ai/events", tags=["Internal"], operation_id="aiListEvents",
            response_model=EventPage, response_model_exclude_none=True)
def ai_list_events(db: Database, user: OptionalActor, status: EventStatus | None = None) -> EventPage:
    return service.list_events(db, status=status, event_type=None, page=1, page_size=50)


@router.post("/internal/ai/registrations", tags=["Internal"], operation_id="aiCreateRegistration",
             status_code=201, response_model=AiRegistrationResponse, response_model_exclude_none=True)
def ai_create_registration(body: AiRegistrationRequest, db: Database,
                           user: OptionalActor) -> AiRegistrationResponse:
    return service.register_from_chat(db, body)
