from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LeaveStatus = Literal["pending", "approved", "rejected", "cancelled"]
LeaveType = Literal["sick", "personal", "emergency"]
StudentStatus = Literal["active", "graduated", "suspended", "withdrawn"]


class StudentInfo(BaseModel):
    id: int
    user_id: int
    student_no: str | None = None
    school: str | None = None
    major: str | None = None
    grade: str | None = None
    abroad_country: str | None = None
    class_teacher_id: int | None = None
    status: StudentStatus


class StudentProfile(StudentInfo):
    real_name: str | None = None
    username: str | None = None
    contact_info: str | None = None
    enroll_date: date | None = None
    class_teacher_name: str | None = None


class StudentRosterItem(StudentInfo):
    real_name: str | None = None
    username: str | None = None
    class_teacher_name: str | None = None
    enroll_date: date | None = None


class StudentRosterPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[StudentRosterItem]


class StudentProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_no: str | None = Field(default=None, max_length=32)
    school: str | None = Field(default=None, max_length=128)
    major: str | None = Field(default=None, max_length=128)
    grade: str | None = Field(default=None, max_length=32)
    abroad_country: str | None = Field(default=None, max_length=64)
    enroll_date: date | None = None
    status: StudentStatus | None = None


class StudentTransferRequest(BaseModel):
    class_teacher_id: int
    reason: str | None = Field(default=None, max_length=255)


class StudentTransferResult(BaseModel):
    student_id: int
    class_teacher_id: int
    previous_class_teacher_id: int | None = None
    leave_count: int
    ticket_count: int
    alert_count: int


class LeaveCreateRequest(BaseModel):
    leave_type: LeaveType
    start_time: datetime
    end_time: datetime
    reason: str = Field(max_length=2000)
    attachment_file_id: str | None = None


class LeaveDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=512)


class LeaveRequest(BaseModel):
    id: int
    student_id: int
    leave_type: LeaveType
    start_time: datetime | None = None
    end_time: datetime | None = None
    reason: str | None = None
    attachment_url: str | None = None
    status: LeaveStatus
    approver_id: int | None = None
    approval_comment: str | None = None
    approval_time: datetime | None = None
    create_time: datetime


class LeaveRequestPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[LeaveRequest]
