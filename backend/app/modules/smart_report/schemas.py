from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

ReportType = Literal[
    "customer_ops", "daily_summary", "weekly_summary", "psych_weekly", "complaint_weekly",
]
ReportState = Literal["generating", "completed", "failed"]


class ReportGenerateRequest(BaseModel):
    report_type: ReportType
    period_start: date | None = None
    period_end: date | None = None


class SmartReport(BaseModel):
    id: int
    report_type: ReportType
    report_title: str
    period_start: date | None = None
    period_end: date | None = None
    status: ReportState
    generated_by: int | None = None
    generator_name: str | None = None
    content: dict | None = None
    error_message: str | None = None
    create_time: datetime


class SmartReportPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[SmartReport]
