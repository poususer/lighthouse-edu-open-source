from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

ReportStatus = Literal["draft", "submitted"]
ReportHistoryAction = Literal["legacy", "submitted", "revised", "reopened"]


class DailyReportCreateRequest(BaseModel):
    report_date: date | None = None
    raw_content: str


class AiDailyReportRequest(DailyReportCreateRequest):
    report_date: date
    content: str | None = None
    key_progress: list[str] | None = None
    risks: list[str] | None = None
    next_plan: str | None = None


class DailyReportUpdateRequest(BaseModel):
    content: str | None = None
    key_progress: list[str] | None = None
    risks: list[str] | None = None
    next_plan: str | None = None
    status: ReportStatus | None = None


class DailyReport(BaseModel):
    id: int
    employee_id: int
    report_date: date
    raw_content: str | None = None
    content: str
    key_progress: list[str] | None = None
    risks: list[str] | None = None
    next_plan: str | None = None
    status: ReportStatus
    create_time: datetime
    first_submitted_time: datetime | None = None
    revision_deadline: datetime | None = None
    last_modified_time: datetime | None = None
    version_count: int = 0
    can_revise: bool = False
    can_reopen: bool = False


class DailyReportPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[DailyReport]


class DailyReportHistoryItem(BaseModel):
    id: int
    version_no: int | None = None
    action: ReportHistoryAction
    raw_content: str | None = None
    content: str | None = None
    key_progress: list[str] | None = None
    risks: list[str] | None = None
    next_plan: str | None = None
    actor_employee_id: int
    actor_name: str
    reopen_until: datetime | None = None
    create_time: datetime


class DailyReportHistory(BaseModel):
    items: list[DailyReportHistoryItem]


class PendingEmployee(BaseModel):
    employee_id: int
    real_name: str


class DailyReportSummary(BaseModel):
    period_start: date
    period_end: date
    employee_count: int
    submitted_count: int
    highlights: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    pending_employees: list[PendingEmployee] = Field(default_factory=list)
