from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

DeadlineType = Literal["paper", "exam", "application", "visa", "other"]
DeadlineStatus = Literal["pending", "reminded", "done", "missed"]
DeadlineSource = Literal["personal", "general"]
Stage = Literal[
    "document_prep", "submitted", "under_review",
    "offer_received", "visa_processing", "enrolled",
]


class Deadline(BaseModel):
    id: int
    student_id: int | None = None
    deadline_type: DeadlineType
    title: str
    description: str | None = None
    deadline: datetime
    status: DeadlineStatus
    source: DeadlineSource = "personal"
    done_time: datetime | None = None
    reminder_enabled: bool = True
    reminder_days: list[int] = Field(default_factory=lambda: [7, 3, 1])


class DeadlineCreateRequest(BaseModel):
    deadline_type: DeadlineType
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    deadline: datetime
    reminder_enabled: bool = True
    reminder_days: list[int] | None = None


class DeadlineUpdateRequest(BaseModel):
    deadline_type: DeadlineType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    deadline: datetime | None = None
    reminder_enabled: bool | None = None
    reminder_days: list[int] | None = None


class DeadlineCompleteRequest(BaseModel):
    done: bool = True


class DeadlineOverviewStudent(BaseModel):
    student_id: int
    student_name: str


class DeadlineOverviewItem(BaseModel):
    deadline_id: int
    student_id: int
    student_name: str
    deadline_type: DeadlineType
    title: str
    deadline: datetime
    status: DeadlineStatus
    done_time: datetime | None = None


class GeneralDeadlineOverview(BaseModel):
    deadline_id: int
    deadline_type: DeadlineType
    title: str
    deadline: datetime
    completed_count: int
    total_count: int
    incomplete_students: list[DeadlineOverviewStudent] = Field(default_factory=list)


class DeadlineOverview(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[DeadlineOverviewItem]
    general: list[GeneralDeadlineOverview]


class ApplicationProgress(BaseModel):
    id: int
    student_id: int
    target_school: str
    target_major: str | None = None
    stage: Stage
    progress_detail: str | None = None
    deadline: date | None = None
    next_action: str | None = None
    handler_id: int | None = None
    handler_name: str | None = None
    acknowledged: bool = False
    ack_time: datetime | None = None


class ProgressCreateRequest(BaseModel):
    target_school: str = Field(min_length=1, max_length=128)
    target_major: str | None = Field(default=None, max_length=128)
    stage: Stage = "document_prep"
    progress_detail: str | None = None
    deadline: date | None = None
    next_action: str | None = Field(default=None, max_length=255)
    handler_id: int | None = None


class ProgressUpdateRequest(BaseModel):
    target_school: str | None = Field(default=None, min_length=1, max_length=128)
    target_major: str | None = Field(default=None, max_length=128)
    stage: Stage | None = None
    progress_detail: str | None = None
    deadline: date | None = None
    next_action: str | None = Field(default=None, max_length=255)
