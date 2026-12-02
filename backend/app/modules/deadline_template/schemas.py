from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.academic.schemas import DeadlineType

TemplateStatus = Literal["active", "disabled"]


class DeadlineTemplateItem(BaseModel):
    id: int
    title: str
    deadline_type: DeadlineType
    description: str | None = None
    offset_days: int
    reminder_enabled: bool = True
    reminder_days: list[int] = Field(default_factory=lambda: [7, 3, 1])
    sort_order: int


class DeadlineTemplate(BaseModel):
    id: int
    name: str
    description: str | None = None
    school: str | None = None
    country: str | None = None
    source_file_id: int | None = None
    creator_id: int
    status: TemplateStatus
    create_time: datetime
    update_time: datetime
    items: list[DeadlineTemplateItem] = Field(default_factory=list)


class DeadlineTemplateList(BaseModel):
    items: list[DeadlineTemplate]


class DeadlineTemplateItemInput(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    deadline_type: DeadlineType = "other"
    description: str | None = Field(default=None, max_length=1000)
    offset_days: int = Field(default=0, ge=-3650, le=3650)
    reminder_enabled: bool = True
    reminder_days: list[int] = Field(default_factory=lambda: [7, 3, 1])


class DeadlineTemplateCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    school: str | None = Field(default=None, max_length=128)
    country: str | None = Field(default=None, max_length=64)
    items: list[DeadlineTemplateItemInput] = Field(min_length=1, max_length=50)


class DeadlineTemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    school: str | None = Field(default=None, max_length=128)
    country: str | None = Field(default=None, max_length=64)
    items: list[DeadlineTemplateItemInput] | None = Field(default=None, max_length=50)


class DeadlineTemplateExtractResult(BaseModel):
    items: list[DeadlineTemplateItemInput]


class DeadlineTemplateApplyRequest(BaseModel):
    student_ids: list[int] = Field(min_length=1, max_length=200)
    base_date: date


class DeadlineTemplateApplyStudent(BaseModel):
    student_id: int
    inserted: int = 0
    skipped: int = 0
    error: str | None = None


class DeadlineTemplateApplyResult(BaseModel):
    students: list[DeadlineTemplateApplyStudent]
    inserted_total: int
    skipped_total: int
