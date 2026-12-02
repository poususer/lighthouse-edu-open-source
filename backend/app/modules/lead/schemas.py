from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

LeadStatus = Literal["new", "contacting", "qualified", "signed", "lost"]
Gender = Literal["M", "F", "U"]
FollowType = Literal["phone", "wechat", "meeting", "email", "other"]
ContractStatus = Literal["pending", "auto_approved", "approved", "rejected"]
ContractAiState = Literal["passed", "failed", "uncertain", "unavailable"]


class LeadCreateRequest(BaseModel):
    customer_name: str = Field(max_length=64)
    contact_info: str | None = Field(default=None, max_length=128)
    gender: Gender | None = None
    age: int | None = Field(default=None, ge=0, le=255)
    education_level: str | None = Field(default=None, max_length=64)
    intended_country: str | None = Field(default=None, max_length=128)
    intended_major: str | None = Field(default=None, max_length=128)
    background_info: str | None = None
    customer_profile_id: int | None = None
    source_channel: str | None = Field(default=None, max_length=64)
    owner_employee_id: int | None = None
    remark: str | None = None
    chat_session_id: str | None = Field(default=None, max_length=64)


class LeadUpdateRequest(BaseModel):
    status: LeadStatus | None = None
    owner_employee_id: int | None = None
    lost_reason: str | None = Field(default=None, max_length=255)
    remark: str | None = None
    last_contact_time: datetime | None = None


class ConvertLeadToStudentRequest(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,32}$")
    password: SecretStr | None = Field(default=None, min_length=8)
    student_no: str | None = Field(default=None, max_length=32)
    school: str | None = Field(default=None, max_length=128)
    major: str | None = Field(default=None, max_length=128)
    grade: str | None = Field(default=None, max_length=32)
    abroad_country: str | None = Field(default=None, max_length=64)
    enroll_date: date | None = None
    class_teacher_id: int | None = None


class StudentAccount(BaseModel):
    student_id: int
    user_id: int
    username: str
    temporary_password: str
    student_no: str | None = None


class FollowUpCreateRequest(BaseModel):
    follow_type: FollowType | None = None
    content: str
    next_plan: str | None = Field(default=None, max_length=255)


class ContractSubmitRequest(BaseModel):
    file_id: str = Field(max_length=36)
    attachment_ids: list[str] = Field(default_factory=list, max_length=10)
    note: str | None = Field(default=None, max_length=500)


class ContractReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=500)


class LeadContract(BaseModel):
    id: int
    lead_id: int
    file_id: str
    file_name: str | None = None
    attachment_ids: list[str] = Field(default_factory=list)
    note: str | None = None
    submitter_id: int
    submit_time: datetime
    ai_state: ContractAiState
    ai_issues: list[str] = Field(default_factory=list)
    ai_key_facts: dict = Field(default_factory=dict)
    status: ContractStatus
    reviewer_id: int | None = None
    review_time: datetime | None = None
    review_comment: str | None = None


class ContractList(BaseModel):
    items: list[LeadContract]


class PendingContract(LeadContract):
    customer_name: str


class PendingContractList(BaseModel):
    items: list[PendingContract]


class StudentDraft(BaseModel):
    school: str | None = None
    major: str | None = None
    grade: str | None = None
    enroll_date: date | None = None
    abroad_country: str | None = None
    class_teacher_id: int | None = None
    username: str | None = None
    basis: dict[str, str] = Field(default_factory=dict)


class Lead(BaseModel):
    id: int
    customer_name: str
    contact_info: str | None = None
    gender: Gender | None = None
    age: int | None = None
    education_level: str | None = None
    intended_country: str | None = None
    intended_major: str | None = None
    background_info: str | None = None
    customer_profile_id: int | None = None
    source_channel: str | None = None
    status: LeadStatus
    owner_employee_id: int | None = None
    student_id: int | None = None
    last_contact_time: datetime | None = None
    lost_reason: str | None = None
    remark: str | None = None
    create_time: datetime


class FollowUp(BaseModel):
    id: int
    lead_id: int
    employee_id: int
    follow_type: FollowType | None = None
    content: str
    next_plan: str | None = None
    create_time: datetime


class ProfileSummary(BaseModel):
    match_result: str | None = None
    matched_product: str | None = None
    match_score: float | None = None
    match_reason: str | None = None


class LeadDetail(Lead):
    follow_ups: list[FollowUp] = Field(default_factory=list)
    profile_summary: ProfileSummary | None = None
    chat_session_id: str | None = None


class LeadPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[Lead]


class AiLeadUpsertRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=64)
    contact_info: str = Field(min_length=1, max_length=128)
    background_info: str | None = None
    intended_country: str | None = Field(default=None, max_length=128)
    intended_major: str | None = Field(default=None, max_length=128)
    source_channel: str | None = Field(default=None, max_length=64)
    chat_session_id: str | None = Field(default=None, max_length=64)
    owner_employee_id: int | None = None


class AiFollowUpRequest(FollowUpCreateRequest):
    lead_id: int
    follow_type: FollowType = "other"


class LeadList(BaseModel):
    items: list[Lead]
    total: int
