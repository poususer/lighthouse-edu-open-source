from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

RiskLevel = Literal["low", "medium", "high"]
AlertStatus = Literal["pending", "following", "resolved", "dismissed"]


class PsychRecordRequest(BaseModel):
    emotion_tag: str = Field(max_length=64)
    emotion_score: int = Field(ge=0, le=100)
    content: str
    trigger_keywords: list[str] | None = None
    risk_level: RiskLevel | None = None


class PsychRecordResult(BaseModel):
    record_id: int
    alert_created: bool
    alert_id: int | None = None
    risk_level: RiskLevel


class PsychAlert(BaseModel):
    id: int
    student_id: int
    trigger_reason: str | None = None
    risk_level: RiskLevel
    status: AlertStatus
    teacher_id: int | None = None
    follow_record: str | None = None
    create_time: datetime


class PsychAlertPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[PsychAlert]


class PsychAlertUpdateRequest(BaseModel):
    status: Literal["following", "resolved", "dismissed"]
    follow_record: str | None = None
    teacher_id: int | None = None


class PsychRecordBrief(BaseModel):
    emotion_tag: str | None = None
    emotion_score: int | None = None
    record_date: date
    trigger_keywords: list[str] | None = None


class PsychProfile(BaseModel):
    student_id: int
    latest_emotion_tag: str | None = None
    emotion_score: int | None = None
    last_interaction_time: datetime | None = None
    risk_level: RiskLevel
    weekly_summary: dict | None = None
    records: list[PsychRecordBrief]
    alerts: list[PsychAlert]
