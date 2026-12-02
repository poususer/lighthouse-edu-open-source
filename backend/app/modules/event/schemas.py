from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.lead.schemas import Lead

EventType = Literal["online", "offline", "hybrid"]
EventStatus = Literal["upcoming", "ongoing", "ended", "cancelled"]
RegistrationStatus = Literal["registered", "attended", "cancelled", "no_show"]


class Event(BaseModel):
    id: int
    event_name: str
    event_type: EventType
    description: str | None = None
    start_time: datetime
    end_time: datetime | None = None
    location: str | None = None
    max_participants: int | None = None
    current_participants: int
    status: EventStatus


class EventPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[Event]


class EventWriteRequest(BaseModel):
    event_name: str = Field(min_length=1)
    event_type: EventType
    description: str | None = None
    start_time: datetime
    end_time: datetime | None = None
    location: str | None = None
    max_participants: int | None = Field(default=None, gt=0)
    status: EventStatus | None = None


class EventUpdateRequest(BaseModel):
    event_name: str | None = Field(default=None, min_length=1)
    event_type: EventType | None = None
    description: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    location: str | None = None
    max_participants: int | None = Field(default=None, gt=0)
    status: EventStatus | None = None


class Registration(BaseModel):
    id: int
    event_id: int
    user_id: int | None = None
    customer_name: str | None = None
    contact_info: str | None = None
    status: RegistrationStatus
    remark: str | None = None
    create_time: datetime


class RegistrationPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[Registration]


class RegistrationCreateRequest(BaseModel):
    customer_name: str | None = None
    contact_info: str | None = None
    user_id: int | None = None
    remark: str | None = None


class RegistrationUpdateRequest(BaseModel):
    status: RegistrationStatus
    remark: str | None = None


class AiRegistrationRequest(BaseModel):
    event_id: int
    customer_name: str = Field(max_length=64)
    contact_info: str = Field(max_length=128)
    chat_session_id: str | None = Field(default=None, max_length=247)


class AiRegistrationResponse(BaseModel):
    registration: Registration
    lead: Lead


class EventCheckinState(BaseModel):
    enabled: bool
    code: str | None = None
    updated_time: datetime | None = None
    attended_count: int


class EventCheckinUpdateRequest(BaseModel):
    enabled: bool
    rotate: bool = False


class EventCheckinInfo(BaseModel):
    event_name: str
    start_time: datetime
    end_time: datetime | None = None
    location: str | None = None
    open: bool
    reason: str | None = None


class EventCheckinRequest(BaseModel):
    code: str = Field(min_length=1)
    contact: str = Field(min_length=1, max_length=128)
    customer_name: str | None = Field(default=None, max_length=64)


class EventCheckinResult(BaseModel):
    registration_id: int
    status: RegistrationStatus
    already_checked_in: bool
