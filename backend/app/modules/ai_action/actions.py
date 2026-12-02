from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
import secrets
import string
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError
from app.modules.ai_answer_cache import service as answer_cache_service
from app.modules.ai_answer_cache.schemas import CacheChannel
from app.modules.ai_quality import service as quality_service
from app.modules.ai_quality.schemas import (
    AnswerFeedbackCreateRequest,
    FeedbackStatus,
)
from app.modules.ai_action.schemas import MissingField
from app.modules.admin import service as admin_service
from app.modules.admin.schemas import (
    OrganizationCreateRequest,
    OrganizationUpdateRequest,
    UserCreateRequest,
    UserUpdateRequest,
)
from app.modules.auth.schemas import CurrentUser
from app.modules.academic import service as academic_service
from app.modules.audit import service as audit_service
from app.modules.chat import service as chat_service
from app.modules.course import service as course_service
from app.modules.course.schemas import (
    CourseUpdateRequest,
    CourseWriteRequest,
)
from app.modules.event import service as event_service
from app.modules.event.schemas import (
    EventCheckinUpdateRequest,
    EventUpdateRequest,
    EventWriteRequest,
    RegistrationCreateRequest,
    RegistrationUpdateRequest,
)
from app.modules.feedback import service as feedback_service
from app.modules.feedback.schemas import (
    FeedbackResolveRequest,
    FeedbackCreateRequest,
    FeedbackUpdateRequest,
    SatisfactionRequest,
)
from app.modules.lead import service as lead_service
from app.modules.lead.schemas import (
    FollowUpCreateRequest,
    LeadCreateRequest,
    LeadStatus,
    LeadUpdateRequest,
)
from app.modules.notification import service as notification_service
from app.modules.psych import service as psych_service
from app.modules.psych.schemas import (
    PsychAlertUpdateRequest,
    PsychRecordRequest,
)
from app.modules.report import service as report_service
from app.modules.report.schemas import (
    DailyReportCreateRequest,
    DailyReportUpdateRequest,
)
from app.modules.score import service as score_service
from app.modules.score.schemas import ScoreCreateRequest, ScoreUpdateRequest
from app.modules.smart_report import service as smart_report_service
from app.modules.smart_report.schemas import ReportGenerateRequest
from app.modules.student_service import service as student_service
from app.modules.student_service.schemas import (
    LeaveCreateRequest,
    LeaveDecisionRequest,
)
from app.modules.todo import service as todo_service
from app.modules.todo.schemas import TodoStatus, TodoUpdateRequest


@dataclass(frozen=True)
class FieldSpec:
    label: str
    question: str


@dataclass(frozen=True)
class ActionSpec:
    name: str
    title: str
    roles: frozenset[str]
    fields: dict[str, FieldSpec]
    write: bool
    confirm_fields: tuple[str, ...]
    prepare: Callable[[dict[str, Any]], tuple[dict[str, Any], list[str]]]
    executor: Callable[[Session, CurrentUser, dict[str, Any]], Any]
    resolve: Callable[
        [Session, CurrentUser, dict[str, Any]], tuple[dict[str, Any], list[MissingField]]
    ] | None = None


class IdRequest(BaseModel):
    user_id: int | None = None
    org_id: int | None = None
    course_id: int | None = None
    event_id: int | None = None
    ticket_id: int | None = None
    registration_id: int | None = None
    notification_id: int | None = None
    todo_id: int | None = None
    lead_id: int | None = None
    report_id: int | None = None
    smart_report_id: int | None = None
    score_id: int | None = None
    alert_id: int | None = None


class StatusQuery(BaseModel):
    status: str | None = None


class SemesterQuery(BaseModel):
    semester: str | None = None


class EventRegistrationParameters(BaseModel):
    event_id: int
    remark: str | None = None


class RegistrationCancelParameters(BaseModel):
    registration_id: int


class FeedbackRateParameters(BaseModel):
    ticket_id: int
    satisfaction: int


class NotificationReadParameters(BaseModel):
    notification_id: int


class TodoUpdateParameters(BaseModel):
    todo_id: int
    status: TodoStatus


class LeadCreateParameters(LeadCreateRequest):
    pass


class LeadUpdateParameters(BaseModel):
    lead_id: int
    status: LeadStatus
    lost_reason: str | None = Field(default=None, max_length=255)


class LeadAssignParameters(BaseModel):
    lead_id: int
    owner_employee_id: int


class LeadRemarkParameters(BaseModel):
    lead_id: int
    remark: str = Field(min_length=1)


class LeadFollowUpParameters(FollowUpCreateRequest):
    lead_id: int


class LeadQuery(BaseModel):
    status: LeadStatus | None = None
    keyword: str | None = None
    source_channel: str | None = None
    pool: bool = False


class LeadClaimParameters(BaseModel):
    query: str | None = Field(default=None, max_length=128)
    lead_id: int | None = None
    customer_name: str | None = Field(default=None, max_length=64)
    contact_info: str | None = Field(default=None, max_length=128)
    source_channel: str | None = Field(default=None, max_length=64)


class ReportCreateParameters(BaseModel):
    raw_content: str = Field(min_length=1)
    report_date: date | None = None
    submit: bool = True


class ReportQuery(BaseModel):
    employee_id: int | None = None
    from_date: date | None = None
    to_date: date | None = None
    status: str | None = None


class ReportSummaryQuery(BaseModel):
    from_date: date
    to_date: date
    department_id: int | None = None


class ReportUpdateParameters(BaseModel):
    report_id: int
    content: str = Field(min_length=1)
    key_progress: list[str] | None = None
    risks: list[str] | None = None
    next_plan: str | None = None
    status: str | None = None


class SmartReportParameters(BaseModel):
    report_type: str
    period_start: date | None = None
    period_end: date | None = None


class SmartReportQuery(BaseModel):
    report_type: str | None = None


class AdminUserQuery(BaseModel):
    user_type: str | None = None
    keyword: str | None = None
    status: str | None = None


class AdminUserCreateParameters(BaseModel):
    username: str
    real_name: str
    user_type: str
    role_code: str
    department: str | None = None
    contact_info: str | None = None


class AdminUserUpdateParameters(BaseModel):
    user_id: int
    real_name: str | None = None
    role_code: str | None = None
    department: str | None = None
    contact_info: str | None = None
    status: str | None = None


class AdminPasswordResetParameters(BaseModel):
    user_id: int


class OrganizationCreateParameters(BaseModel):
    org_name: str
    org_level: int
    parent_id: int | None = None
    manager_id: int | None = None
    sort_order: int = 0


class OrganizationUpdateParameters(BaseModel):
    org_id: int
    org_name: str | None = None
    parent_id: int | None = None
    manager_id: int | None = None
    sort_order: int | None = None
    status: int | None = None


class CourseQuery(BaseModel):
    category: str | None = None
    keyword: str | None = None
    status: int | None = None


class CourseUpdateParameters(CourseUpdateRequest):
    course_id: int


class EventQuery(BaseModel):
    status: str | None = None
    event_type: str | None = None


class EventUpdateParameters(EventUpdateRequest):
    event_id: int


class EventRegistrationQuery(BaseModel):
    event_id: int


class EventRegistrationUpdateParameters(BaseModel):
    registration_id: int
    status: str
    remark: str | None = None


class EventCheckinQuery(BaseModel):
    event_id: int


class EventCheckinUpdateParameters(BaseModel):
    event_id: int
    enabled: bool
    rotate: bool = False


class AuditLogQuery(BaseModel):
    actor_user_id: int | None = None
    operation_id: str | None = None
    action: str | None = None
    object_type: str | None = None
    object_id: str | None = None
    result: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None


class ChatUsageQuery(BaseModel):
    on: date | None = None


class AnswerCacheStatsQuery(BaseModel):
    channel: CacheChannel | None = None
    access_scope: Literal["anonymous", "student", "staff", "admin"] | None = None
    knowledge_domain: str | None = None


class AnswerCacheScopeInvalidateParameters(BaseModel):
    channel: CacheChannel
    access_scope: Literal["anonymous", "student", "staff", "admin"] | None = None
    knowledge_domain: str | None = None


class AnswerCacheEntryInvalidateParameters(BaseModel):
    cache_key: str = Field(min_length=64, max_length=64)


class QualityMetricsQuery(BaseModel):
    days: int = Field(default=7, ge=1, le=90)


class AnswerFeedbackParameters(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class QualityFeedbackQuery(BaseModel):
    status: FeedbackStatus | None = None
    channel: CacheChannel | None = None
    limit: int = Field(default=50, ge=1, le=200)


class QualityFeedbackUpdateParameters(BaseModel):
    feedback_id: int
    status: FeedbackStatus
    resolution_note: str | None = Field(default=None, max_length=1000)


class TicketUpdateParameters(BaseModel):
    ticket_id: int
    status: str | None = None
    priority: str | None = None
    assignee_id: int | None = None


class TicketResolveParameters(BaseModel):
    ticket_id: int
    solution: str = Field(min_length=1)
    notify: bool = True


class LeaveDecisionParameters(BaseModel):
    request_id: int
    decision: str
    comment: str = Field(min_length=1)


class StudentScoreQuery(BaseModel):
    student_id: int
    semester: str | None = None


class StudentScoreCreateParameters(ScoreCreateRequest):
    student_id: int


class StudentScoreUpdateParameters(ScoreUpdateRequest):
    score_id: int


class PsychAlertQuery(BaseModel):
    status: str | None = None
    risk_level: str | None = None


class PsychAlertUpdateParameters(PsychAlertUpdateRequest):
    alert_id: int


class PsychProfileQuery(BaseModel):
    student_id: int


LEAVE_TYPE_LABELS = {
    "sick": "病假",
    "personal": "事假",
    "emergency": "紧急假",
}
_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_RELATIVE_DAY_OFFSETS = {
    "今天": 0,
    "明天": 1,
    "明日": 1,
    "后天": 2,
    "大后天": 3,
}
_SICK_LEAVE_WORDS = (
    "病假",
    "生病",
    "发烧",
    "发热",
    "感冒",
    "头疼",
    "头痛",
    "身体不适",
    "不舒服",
    "就医",
    "看病",
)


def _required(value: Any) -> bool:
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def required(value: Any) -> bool:
    return _required(value)


def _normalize_leave_type(value: Any) -> Any:
    aliases = {
        "病假": "sick",
        "生病": "sick",
        "就医": "sick",
        "事假": "personal",
        "个人事务": "personal",
        "紧急": "emergency",
        "紧急假": "emergency",
    }
    text = str(value).strip()
    if text in aliases:
        return aliases[text]
    if any(word in text for word in _SICK_LEAVE_WORDS):
        return "sick"
    if any(word in text for word in ("事假", "个人事务", "私事")):
        return "personal"
    if "紧急" in text:
        return "emergency"
    return text


def _leave_now() -> datetime:
    return datetime.now(_CST).replace(microsecond=0)


def _normalize_datetime(value: Any, *, default_hour: int | None = None) -> Any:
    if value is None or isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip()
        if not text:
            return None
        parsed = None
        if text in _RELATIVE_DAY_OFFSETS:
            day = _leave_now().date() + timedelta(days=_RELATIVE_DAY_OFFSETS[text])
            parsed = datetime.combine(
                day,
                datetime.min.time().replace(hour=default_hour or 0),
                tzinfo=_CST,
            )
        else:
            relative = re.fullmatch(
                r"(今天|明天|明日|后天|大后天)\s*"
                r"(上午|早上|下午|晚上)?\s*"
                r"(\d{1,2})(?:[:：点时](\d{1,2})?)?分?",
                text,
            )
            if relative:
                period, hour_text, minute_text = relative.group(2, 3, 4)
                hour = int(hour_text)
                minute = int(minute_text or 0)
                if not 0 <= hour <= 23 or not 0 <= minute <= 59:
                    return value
                if period in {"下午", "晚上"} and hour < 12:
                    hour += 12
                day = _leave_now().date() + timedelta(
                    days=_RELATIVE_DAY_OFFSETS[relative.group(1)]
                )
                parsed = datetime(
                    day.year, day.month, day.day, hour, minute, tzinfo=_CST,
                )
            else:
                try:
                    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
                except ValueError:
                    return value
                if len(text) == 10 and default_hour is not None:
                    parsed = parsed.replace(hour=default_hour)
    text = str(value).strip()
    if not text:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_CST)
    return parsed


def _normalize_leave(parameters: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(parameters)
    if "leave_type" in normalized:
        normalized["leave_type"] = _normalize_leave_type(normalized["leave_type"])
    for key, default_hour in (("start_time", 9), ("end_time", 18)):
        if key in normalized:
            normalized[key] = _normalize_datetime(
                normalized[key], default_hour=default_hour,
            )
    if isinstance(normalized.get("reason"), str):
        normalized["reason"] = normalized["reason"].strip()
    return normalized


def _normalize_feedback(parameters: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(parameters)
    aliases = {
        "投诉": "complaint",
        "建议": "suggestion",
        "咨询": "consult",
    }
    if "ticket_type" in normalized:
        value = str(normalized["ticket_type"]).strip()
        normalized["ticket_type"] = aliases.get(value, value)
    for key in ("category", "title", "content", "detail"):
        if isinstance(normalized.get(key), str):
            normalized[key] = normalized[key].strip()
    return normalized


def _validate(model: type[BaseModel], parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    try:
        value = model.model_validate(parameters)
    except ValidationError as exc:
        errors = []
        for item in exc.errors():
            location = ".".join(str(part) for part in item["loc"])
            errors.append(f"{location}: {item['msg']}")
        return parameters, errors
    return value.model_dump(mode="json"), []


def _prepare_leave(parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    return _validate(LeaveCreateRequest, _normalize_leave(parameters))


def _prepare_feedback(parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    return _validate(FeedbackCreateRequest, _normalize_feedback(parameters))


def _prepare_id(parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    return _validate(IdRequest, parameters)


def _prepare_status(parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    return _validate(StatusQuery, parameters)


def _prepare_semester(parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    return _validate(SemesterQuery, parameters)


def _prepare_event_registration(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(EventRegistrationParameters, parameters)


def _prepare_registration_cancel(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(RegistrationCancelParameters, parameters)


def _prepare_feedback_rate(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(FeedbackRateParameters, parameters)
    if errors:
        return normalized, errors
    return normalized, _validate(SatisfactionRequest, normalized)[1]


def _prepare_notification_read(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(NotificationReadParameters, parameters)


def _prepare_todo_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(TodoUpdateParameters, parameters)


def _prepare_psych(parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    return _validate(PsychRecordRequest, parameters)


def _prepare_lead_create(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(LeadCreateParameters, parameters)


def _prepare_lead_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(LeadUpdateParameters, parameters)
    if (
        not errors
        and normalized.get("status") == "lost"
        and not required(normalized.get("lost_reason"))
    ):
        errors.append("lost_reason: 标记流失时必须填写流失原因")
    return normalized, errors


def _prepare_lead_assign(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(LeadAssignParameters, parameters)


def _prepare_lead_remark(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(LeadRemarkParameters, parameters)


def _prepare_lead_follow_up(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(LeadFollowUpParameters, parameters)


def _prepare_lead_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(LeadQuery, parameters)


def _prepare_lead_claim(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(LeadClaimParameters, parameters)


def _prepare_report_create(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(ReportCreateParameters, parameters)


def _prepare_report_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(ReportQuery, parameters)


def _prepare_report_summary(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(ReportSummaryQuery, parameters)


def _prepare_report_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(ReportUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "report_id"
    }
    return normalized, _validate(DailyReportUpdateRequest, body)[1]


def _prepare_smart_report(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(SmartReportParameters, parameters)


def _prepare_smart_report_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(SmartReportQuery, parameters)


def _prepare_ticket_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(TicketUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "ticket_id" and value is not None
    }
    if not body:
        return normalized, ["至少提供一个要更新的工单字段"]
    return normalized, _validate(FeedbackUpdateRequest, body)[1]


def _prepare_ticket_resolve(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(TicketResolveParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "ticket_id"
    }
    return normalized, _validate(FeedbackResolveRequest, body)[1]


def _prepare_leave_decision(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(LeaveDecisionParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "request_id"
    }
    return normalized, _validate(LeaveDecisionRequest, body)[1]


def _prepare_score_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(StudentScoreQuery, parameters)


def _prepare_score_create(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(StudentScoreCreateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "student_id"
    }
    return normalized, _validate(ScoreCreateRequest, body)[1]


def _prepare_score_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(StudentScoreUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "score_id" and value is not None
    }
    if not body:
        return normalized, ["至少提供一个要更新的成绩字段"]
    return normalized, _validate(ScoreUpdateRequest, body)[1]


def _prepare_psych_alert_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(PsychAlertQuery, parameters)


def _prepare_psych_alert_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(PsychAlertUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "alert_id"
    }
    return normalized, _validate(PsychAlertUpdateRequest, body)[1]


def _prepare_psych_profile(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(PsychProfileQuery, parameters)


def _prepare_admin_user_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(AdminUserQuery, parameters)


def _prepare_admin_user_create(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(AdminUserCreateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        "username": normalized["username"],
        "password": "temporary-password",
        "real_name": normalized["real_name"],
        "user_type": normalized["user_type"],
        "role_code": normalized["role_code"],
        "department": normalized.get("department"),
        "contact_info": normalized.get("contact_info"),
    }
    return normalized, _validate(UserCreateRequest, body)[1]


def _prepare_admin_user_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(AdminUserUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "user_id" and value is not None
    }
    if not body:
        return normalized, ["至少提供一个要更新的用户字段"]
    return normalized, _validate(UserUpdateRequest, body)[1]


def _prepare_admin_password_reset(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(AdminPasswordResetParameters, parameters)


def _prepare_organization_create(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(OrganizationCreateRequest, parameters)


def _prepare_organization_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(OrganizationUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "org_id" and value is not None
    }
    if not body:
        return normalized, ["至少提供一个要更新的组织字段"]
    return normalized, _validate(OrganizationUpdateRequest, body)[1]


def _prepare_course_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(CourseQuery, parameters)


def _prepare_course_create(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(CourseWriteRequest, parameters)


def _prepare_course_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(CourseUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "course_id" and value is not None
    }
    if not body:
        return normalized, ["至少提供一个要更新的课程字段"]
    return normalized, _validate(CourseUpdateRequest, body)[1]


def _prepare_event_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(EventQuery, parameters)


def _prepare_event_create(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(EventWriteRequest, parameters)


def _prepare_event_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(EventUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "event_id" and value is not None
    }
    if not body:
        return normalized, ["至少提供一个要更新的活动字段"]
    return normalized, _validate(EventUpdateRequest, body)[1]


def _prepare_event_registration_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(EventRegistrationQuery, parameters)


def _prepare_event_registration_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(EventRegistrationUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "registration_id"
    }
    return normalized, _validate(RegistrationUpdateRequest, body)[1]


def _prepare_event_checkin_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(EventCheckinQuery, parameters)


def _prepare_event_checkin_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(EventCheckinUpdateParameters, parameters)
    if errors:
        return normalized, errors
    body = {
        key: value
        for key, value in normalized.items()
        if key != "event_id"
    }
    return normalized, _validate(EventCheckinUpdateRequest, body)[1]


def _prepare_audit_log_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(AuditLogQuery, parameters)


def _prepare_chat_usage(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(ChatUsageQuery, parameters)


def _prepare_answer_cache_stats(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(AnswerCacheStatsQuery, parameters)


def _prepare_answer_cache_scope_invalidate(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(AnswerCacheScopeInvalidateParameters, parameters)


def _prepare_answer_cache_entry_invalidate(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(AnswerCacheEntryInvalidateParameters, parameters)


def _prepare_quality_metrics(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(QualityMetricsQuery, parameters)


def _prepare_answer_feedback(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(AnswerFeedbackParameters, parameters)


def _prepare_quality_feedback_query(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    return _validate(QualityFeedbackQuery, parameters)


def _prepare_quality_feedback_update(
    parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    normalized, errors = _validate(
        QualityFeedbackUpdateParameters,
        parameters,
    )
    if (
        not errors
        and normalized.get("status") == "resolved"
        and not required(normalized.get("resolution_note"))
    ):
        errors.append("resolution_note: 解决反馈时必须填写处理说明")
    return normalized, errors


def _execute_leave(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = student_service.create_leave(db, actor, LeaveCreateRequest.model_validate(parameters))
    return row.model_dump(mode="json")


def _execute_feedback(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = feedback_service.create_ticket(
        db, actor, FeedbackCreateRequest.model_validate(parameters)
    )
    return row.model_dump(mode="json")


def _execute_student_profile(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return student_service.get_my_info(db, actor).model_dump(mode="json")


def _execute_leave_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = student_service.list_leaves(
        db,
        actor,
        status=parameters.get("status"),
        student_id=None,
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_feedback_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = feedback_service.list_tickets(
        db,
        actor,
        status=parameters.get("status"),
        category=None,
        assignee_id=None,
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_feedback_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return feedback_service.get_ticket(
        db, actor, int(parameters["ticket_id"]),
    ).model_dump(mode="json")


def _execute_feedback_rate(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = feedback_service.rate_ticket(
        db,
        actor,
        int(parameters["ticket_id"]),
        SatisfactionRequest(satisfaction=int(parameters["satisfaction"])),
    )
    return row.model_dump(mode="json")


def _execute_event_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = event_service.list_events(
        db,
        status=parameters.get("status"),
        event_type=None,
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_event_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return event_service.get_event(db, int(parameters["event_id"])).model_dump(mode="json")


def _execute_event_register(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = event_service.register_for_event(
        db,
        int(parameters["event_id"]),
        RegistrationCreateRequest(
            user_id=actor.id,
            remark=parameters.get("remark"),
        ),
        actor=actor,
    )
    return row.model_dump(mode="json")


def _execute_event_cancel(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = event_service.update_registration(
        db,
        actor,
        int(parameters["registration_id"]),
        RegistrationUpdateRequest(status="cancelled"),
    )
    return row.model_dump(mode="json")


def _execute_score_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return score_service.list_my_scores(
        db, actor, parameters.get("semester"),
    ).model_dump(mode="json")


def _execute_progress_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        item.model_dump(mode="json")
        for item in academic_service.list_my_progress(db, actor)
    ]


def _execute_deadline_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        item.model_dump(mode="json")
        for item in academic_service.list_my_deadlines(
            db, actor, parameters.get("status"),
        )
    ]


def _execute_todo_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = todo_service.list_todos(
        db,
        actor,
        status=parameters.get("status"),
        todo_type=None,
        page=1,
        page_size=50,
        pending_first=True,
    )
    return page.model_dump(mode="json")


def _execute_todo_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = todo_service.update_todo(
        db,
        actor,
        int(parameters["todo_id"]),
        TodoUpdateRequest(status=parameters["status"]),
    )
    return row.model_dump(mode="json")


def _execute_notification_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = notification_service.list_notifications(
        db, actor, unread_only=False, page=1, page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_notification_read(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = notification_service.read_notification(
        db, actor, int(parameters["notification_id"]),
    )
    return row.model_dump(mode="json")


def _execute_psych_log(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    row = psych_service.log_record(
        db, actor, PsychRecordRequest.model_validate(parameters),
    )
    return row.model_dump(mode="json")


def _execute_lead_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    pool = bool(parameters.get("pool"))
    page = lead_service.list_leads(
        db,
        actor,
        status=parameters.get("status"),
        statuses=None,
        owner_id=None if pool else actor.id,
        keyword=parameters.get("keyword"),
        source_channel=parameters.get("source_channel"),
        page=1,
        page_size=50,
        pool=pool,
    )
    return page.model_dump(mode="json")


def _execute_lead_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return lead_service.get_lead(
        db, actor, int(parameters["lead_id"]),
    ).model_dump(mode="json")


def _execute_lead_create(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return lead_service.create_lead(
        db, actor, LeadCreateParameters.model_validate(parameters),
    ).model_dump(mode="json")


_LEAD_SOURCE_LABELS = {
    "site": "官网咨询",
    "event": "活动报名",
    "chat": "在线咨询",
}


def _mask_claim_contact(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        return "未登记"
    if "@" in text:
        local, domain = text.split("@", 1)
        return f"{local[:1]}***@{domain}"
    digits = "".join(char for char in text if char.isdigit())
    if len(digits) >= 4:
        return f"尾号 {digits[-4:]}"
    return f"{text[:2]}***"


def _claim_candidate_text(index: int, lead: dict[str, Any]) -> str:
    source_channel = lead.get("source_channel") or ""
    source = _LEAD_SOURCE_LABELS.get(source_channel, source_channel or "来源未知")
    created = lead["create_time"].strftime("%Y-%m-%d") if lead.get("create_time") else ""
    details = [source, _mask_claim_contact(lead.get("contact_info"))]
    if created:
        details.append(created)
    return f"{index}. {lead['customer_name']}（{'，'.join(details)}）"


def resolve_lead_claim(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> tuple[dict[str, Any], list[MissingField]]:
    if parameters.get("lead_id") is not None:
        return parameters, []
    query = str(
        parameters.get("query")
        or parameters.get("contact_info")
        or parameters.get("customer_name")
        or ""
    ).strip()
    query = re.sub(r"^(客户|线索|公共池)+", "", query)
    query = re.sub(r"(的)?线索$", "", query).strip()
    tail = re.search(r"(?:尾号|后四位|最后四位)\s*(\d{4,})", query)
    phone = re.search(r"1\d{10}", query)
    if tail:
        query = tail.group(1)
    elif phone and not query.isdigit():
        query = phone.group(0)
    parameters = {**parameters, "query": query}
    if not query:
        return parameters, []

    candidates = lead_service.claim_candidates(db, query, limit=8)
    if not candidates:
        return parameters, [MissingField(
            name="query",
            label="客户姓名或手机号",
            question=f"公共池里没有找到“{query}”对应的线索。请确认客户姓名，或补充手机号后四位。",
        )]
    if len(candidates) > 1:
        choices = "；".join(
            _claim_candidate_text(index, lead)
            for index, lead in enumerate(candidates, start=1)
        )
        return parameters, [MissingField(
            name="query",
            label="客户姓名或手机号",
            question=f"公共池里有多条匹配：{choices}。请补充手机号后四位或线索来源。",
        )]

    lead = candidates[0]
    return {
        **parameters,
        "lead_id": lead["id"],
        "customer_name": lead["customer_name"],
        "contact_info": lead.get("contact_info"),
        "source_channel": lead.get("source_channel"),
    }, []


def _execute_lead_claim(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return lead_service.claim_lead(
        db, actor, int(parameters["lead_id"]),
    ).model_dump(mode="json")


def _execute_lead_release(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return lead_service.release_lead(
        db, actor, int(parameters["lead_id"]),
    ).model_dump(mode="json")


def _execute_lead_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = LeadUpdateRequest(
        status=parameters["status"],
        lost_reason=parameters.get("lost_reason"),
    )
    return lead_service.update_lead(
        db, actor, int(parameters["lead_id"]), body,
    ).model_dump(mode="json")


def _execute_lead_assign(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = LeadUpdateRequest(owner_employee_id=int(parameters["owner_employee_id"]))
    return lead_service.update_lead(
        db, actor, int(parameters["lead_id"]), body,
    ).model_dump(mode="json")


def _execute_lead_remark(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = LeadUpdateRequest(remark=str(parameters["remark"]))
    return lead_service.update_lead(
        db, actor, int(parameters["lead_id"]), body,
    ).model_dump(mode="json")


def _execute_lead_follow_up(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = FollowUpCreateRequest(
        follow_type=parameters.get("follow_type"),
        content=str(parameters["content"]),
        next_plan=parameters.get("next_plan"),
    )
    return lead_service.add_follow_up(
        db, actor, int(parameters["lead_id"]), body,
    ).model_dump(mode="json")


def _execute_report_create(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = DailyReportCreateRequest(
        report_date=parameters.get("report_date"),
        raw_content=str(parameters["raw_content"]),
    )
    row, _ = report_service.create_report(db, actor, body)
    if parameters.get("submit", True):
        row = report_service.update_report(
            db,
            actor,
            row.id,
            DailyReportUpdateRequest(
                content=str(parameters["raw_content"]),
                status="submitted",
            ),
        )
    return row.model_dump(mode="json")


def _execute_report_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = report_service.list_reports(
        db,
        actor,
        employee_id=parameters.get("employee_id"),
        from_date=parameters.get("from_date"),
        to_date=parameters.get("to_date"),
        status=parameters.get("status"),
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_report_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return report_service.get_report(
        db, actor, int(parameters["report_id"]),
    ).model_dump(mode="json")


def _execute_report_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = DailyReportUpdateRequest.model_validate({
        key: value
        for key, value in parameters.items()
        if key != "report_id"
    })
    return report_service.update_report(
        db, actor, int(parameters["report_id"]), body,
    ).model_dump(mode="json")


def _execute_report_history(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return report_service.list_history(
        db, actor, int(parameters["report_id"]),
    ).model_dump(mode="json")


def _execute_report_reopen(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return report_service.reopen_report(
        db, actor, int(parameters["report_id"]),
    ).model_dump(mode="json")


def _execute_report_summary(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return report_service.get_summary(
        db,
        actor,
        from_date=parameters["from_date"],
        to_date=parameters["to_date"],
        department_id=parameters.get("department_id"),
    ).model_dump(mode="json")


def _execute_smart_report_generate(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = ReportGenerateRequest.model_validate(parameters)
    return smart_report_service.generate(
        db, actor, body,
    ).model_dump(mode="json")


def _execute_smart_report_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = smart_report_service.list_reports(
        db, parameters.get("report_type"), page=1, page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_smart_report_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return smart_report_service.get_report(
        db, int(parameters["smart_report_id"]),
    ).model_dump(mode="json")


def _execute_ticket_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = feedback_service.list_tickets(
        db,
        actor,
        status=parameters.get("status"),
        category=None,
        assignee_id=None,
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_ticket_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = FeedbackUpdateRequest.model_validate({
        key: value
        for key, value in parameters.items()
        if key != "ticket_id" and value is not None
    })
    return feedback_service.update_ticket(
        db, actor, int(parameters["ticket_id"]), body,
    ).model_dump(mode="json")


def _execute_ticket_resolve(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = FeedbackResolveRequest(
        solution=str(parameters["solution"]),
        notify=bool(parameters.get("notify", True)),
    )
    return feedback_service.resolve_ticket(
        db, actor, int(parameters["ticket_id"]), body,
    ).model_dump(mode="json")


def _execute_leave_decision(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = LeaveDecisionRequest(
        decision=parameters["decision"],
        comment=str(parameters["comment"]),
    )
    return student_service.decide_leave(
        db, actor, int(parameters["request_id"]), body,
    ).model_dump(mode="json")


def _execute_employee_leave_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = student_service.list_leaves(
        db,
        actor,
        status=parameters.get("status"),
        student_id=None,
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_score_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return score_service.internal_list_scores(
        db,
        actor,
        int(parameters["student_id"]),
        parameters.get("semester"),
    ).model_dump(mode="json")


def _execute_score_create(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = ScoreCreateRequest(
        course_name=str(parameters["course_name"]),
        score=float(parameters["score"]),
        semester=str(parameters["semester"]),
        credit=parameters.get("credit"),
    )
    return score_service.create_score(
        db, actor, int(parameters["student_id"]), body,
    ).model_dump(mode="json")


def _execute_score_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = ScoreUpdateRequest(
        score=parameters.get("score"),
        credit=parameters.get("credit"),
    )
    return score_service.update_score(
        db, actor, int(parameters["score_id"]), body,
    ).model_dump(mode="json")


def _execute_psych_alert_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = psych_service.list_alerts(
        db,
        actor,
        status=parameters.get("status"),
        risk_level=parameters.get("risk_level"),
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_psych_alert_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = PsychAlertUpdateRequest(
        status=parameters["status"],
        follow_record=parameters.get("follow_record"),
        teacher_id=parameters.get("teacher_id"),
    )
    return psych_service.update_alert(
        db, actor, int(parameters["alert_id"]), body,
    ).model_dump(mode="json")


def _execute_psych_profile(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return psych_service.get_profile(
        db, actor, int(parameters["student_id"]),
    ).model_dump(mode="json")


def _temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    return "".join(secrets.choice(alphabet) for _ in range(16))


def _execute_admin_user_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = admin_service.list_users(
        db,
        user_type=parameters.get("user_type"),
        keyword=parameters.get("keyword"),
        status=parameters.get("status"),
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_admin_user_create(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    password = _temporary_password()
    body = UserCreateRequest.model_validate({
        **parameters,
        "password": password,
    })
    user = admin_service.create_user(db, body)
    return {
        "user": user.model_dump(mode="json"),
        "temporary_password": password,
    }


def _execute_admin_user_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = UserUpdateRequest.model_validate({
        key: value
        for key, value in parameters.items()
        if key != "user_id" and value is not None
    })
    return admin_service.update_user(
        db, actor, int(parameters["user_id"]), body,
    ).model_dump(mode="json")


def _execute_admin_password_reset(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    user_id = int(parameters["user_id"])
    result = admin_service.reset_password(db, user_id, None)
    return {
        "user_id": user_id,
        "temporary_password": result.temporary_password,
    }


def _execute_organization_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        item.model_dump(mode="json")
        for item in admin_service.list_organizations(db)
    ]


def _execute_organization_tree(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        item.model_dump(mode="json")
        for item in admin_service.org_tree(db)
    ]


def _execute_organization_create(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = OrganizationCreateRequest.model_validate(parameters)
    return admin_service.create_organization(
        db, body,
    ).model_dump(mode="json")


def _execute_organization_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = OrganizationUpdateRequest.model_validate({
        key: value
        for key, value in parameters.items()
        if key != "org_id" and value is not None
    })
    return admin_service.update_organization(
        db, int(parameters["org_id"]), body,
    ).model_dump(mode="json")


def _execute_course_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = course_service.list_courses(
        db,
        actor,
        category=parameters.get("category"),
        keyword=parameters.get("keyword"),
        status=parameters.get("status"),
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_course_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return course_service.get_course(
        db, actor, int(parameters["course_id"]),
    ).model_dump(mode="json")


def _execute_course_create(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = CourseWriteRequest.model_validate(parameters)
    return course_service.create_course(db, body).model_dump(mode="json")


def _execute_course_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = CourseUpdateRequest.model_validate({
        key: value
        for key, value in parameters.items()
        if key != "course_id" and value is not None
    })
    return course_service.update_course(
        db, int(parameters["course_id"]), body,
    ).model_dump(mode="json")


def _execute_course_take_down(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    course_id = int(parameters["course_id"])
    course_service.delete_course(db, course_id)
    return {"id": course_id, "status": 0, "action": "taken_down"}


def _execute_event_admin_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = event_service.list_events(
        db,
        status=parameters.get("status"),
        event_type=parameters.get("event_type"),
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_event_admin_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return event_service.get_event(
        db, int(parameters["event_id"]),
    ).model_dump(mode="json")


def _execute_event_create(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = EventWriteRequest.model_validate(parameters)
    return event_service.create_event(db, body).model_dump(mode="json")


def _execute_event_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = EventUpdateRequest.model_validate({
        key: value
        for key, value in parameters.items()
        if key != "event_id" and value is not None
    })
    return event_service.update_event(
        db, int(parameters["event_id"]), body,
    ).model_dump(mode="json")


def _execute_event_registration_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    page = event_service.list_registrations(
        db, int(parameters["event_id"]), page=1, page_size=100,
    )
    return page.model_dump(mode="json")


def _execute_event_registration_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = RegistrationUpdateRequest(
        status=parameters["status"],
        remark=parameters.get("remark"),
    )
    return event_service.update_registration(
        db, actor, int(parameters["registration_id"]), body,
    ).model_dump(mode="json")


def _execute_event_checkin_get(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return event_service.get_checkin_state(
        db, int(parameters["event_id"]),
    ).model_dump(mode="json")


def _execute_event_checkin_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    body = EventCheckinUpdateRequest(
        enabled=bool(parameters["enabled"]),
        rotate=bool(parameters.get("rotate", False)),
    )
    return event_service.update_checkin_state(
        db, int(parameters["event_id"]), body,
    ).model_dump(mode="json")


def _execute_audit_log_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    audit.record_read("audit_log_list", action="audit_query")
    page = audit_service.list_logs(
        db,
        actor_user_id=parameters.get("actor_user_id"),
        operation_id=parameters.get("operation_id"),
        action=parameters.get("action"),
        object_type=parameters.get("object_type"),
        object_id=parameters.get("object_id"),
        result=parameters.get("result"),
        start_time=parameters.get("start_time"),
        end_time=parameters.get("end_time"),
        page=1,
        page_size=50,
    )
    return page.model_dump(mode="json")


def _execute_chat_usage(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return chat_service.chat_usage(
        db, parameters.get("on"),
    ).model_dump(mode="json")


def _execute_answer_cache_stats(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return answer_cache_service.stats(
        db,
        channel=parameters.get("channel"),
        access_scope=parameters.get("access_scope"),
        knowledge_domain=parameters.get("knowledge_domain"),
    ).model_dump(mode="json")


def _execute_answer_cache_scope_invalidate(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return answer_cache_service.invalidate_scope(
        db,
        channel=str(parameters["channel"]),
        access_scope=parameters.get("access_scope"),
        knowledge_domain=parameters.get("knowledge_domain"),
    ).model_dump(mode="json")


def _execute_answer_cache_entry_invalidate(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return {
        "deleted_count": answer_cache_service.invalidate_entry(
            db,
            str(parameters["cache_key"]),
        ),
    }


def _execute_quality_metrics(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return quality_service.metrics(
        db,
        days=int(parameters.get("days", 7)),
    ).model_dump(mode="json")


def _execute_answer_feedback(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return quality_service.record_feedback(
        db,
        actor,
        AnswerFeedbackCreateRequest.model_validate(parameters),
    ).model_dump(mode="json")


def _execute_quality_feedback_list(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return quality_service.list_feedback(
        db,
        status=parameters.get("status"),
        channel=parameters.get("channel"),
        limit=int(parameters.get("limit", 50)),
    ).model_dump(mode="json")


def _execute_quality_feedback_update(
    db: Session, actor: CurrentUser, parameters: dict[str, Any],
) -> dict[str, Any]:
    return quality_service.update_feedback(
        db,
        int(parameters["feedback_id"]),
        status=str(parameters["status"]),
        resolution_note=parameters.get("resolution_note"),
    ).model_dump(mode="json")


SPECS: dict[str, ActionSpec] = {
    "student.leave.create": ActionSpec(
        name="student.leave.create",
        title="提交请假申请",
        roles=frozenset({"student"}),
        fields={
            "leave_type": FieldSpec("请假类型", "这次是病假、事假还是紧急假？"),
            "start_time": FieldSpec("开始时间", "请假从哪一天几点开始？"),
            "end_time": FieldSpec("结束时间", "请假到哪一天几点结束？"),
            "reason": FieldSpec("请假原因", "请简要说明请假原因。"),
        },
        write=True,
        confirm_fields=("leave_type", "start_time", "end_time", "reason"),
        prepare=_prepare_leave,
        executor=_execute_leave,
    ),
    "student.leave.list": ActionSpec(
        name="student.leave.list",
        title="查询我的请假",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_leave_list,
    ),
    "student.feedback.create": ActionSpec(
        name="student.feedback.create",
        title="提交反馈工单",
        roles=frozenset({"student"}),
        fields={
            "ticket_type": FieldSpec("反馈类型", "这是投诉、建议还是咨询？"),
            "title": FieldSpec("标题", "请用一句话概括反馈内容。"),
            "content": FieldSpec("具体内容", "请说明具体问题、诉求或建议。"),
        },
        write=True,
        confirm_fields=("ticket_type", "title", "content"),
        prepare=_prepare_feedback,
        executor=_execute_feedback,
    ),
    "student.feedback.list": ActionSpec(
        name="student.feedback.list",
        title="查询我的反馈",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_feedback_list,
    ),
    "student.feedback.get": ActionSpec(
        name="student.feedback.get",
        title="查看反馈详情",
        roles=frozenset({"student"}),
        fields={"ticket_id": FieldSpec("工单编号", "请输入要查看的反馈工单编号。")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_feedback_get,
    ),
    "student.feedback.rate": ActionSpec(
        name="student.feedback.rate",
        title="评价已解决的反馈",
        roles=frozenset({"student"}),
        fields={
            "ticket_id": FieldSpec("工单编号", "要给哪个反馈工单评分？请提供工单编号。"),
            "satisfaction": FieldSpec("满意度", "请给处理结果打 1 到 5 星。"),
        },
        write=True,
        confirm_fields=("ticket_id", "satisfaction"),
        prepare=_prepare_feedback_rate,
        executor=_execute_feedback_rate,
    ),
    "student.event.list": ActionSpec(
        name="student.event.list",
        title="查询活动",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_event_list,
    ),
    "student.event.get": ActionSpec(
        name="student.event.get",
        title="查看活动详情",
        roles=frozenset({"student"}),
        fields={"event_id": FieldSpec("活动编号", "想看哪个活动？请提供活动编号。")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_event_get,
    ),
    "student.event.register": ActionSpec(
        name="student.event.register",
        title="报名活动",
        roles=frozenset({"student"}),
        fields={
            "event_id": FieldSpec("活动编号", "要报名哪个活动？请提供活动编号。"),
        },
        write=True,
        confirm_fields=("event_id",),
        prepare=_prepare_event_registration,
        executor=_execute_event_register,
    ),
    "student.event.cancel_registration": ActionSpec(
        name="student.event.cancel_registration",
        title="取消活动报名",
        roles=frozenset({"student"}),
        fields={
            "registration_id": FieldSpec(
                "报名编号", "要取消哪条报名？请提供报名编号。"
            ),
        },
        write=True,
        confirm_fields=("registration_id",),
        prepare=_prepare_registration_cancel,
        executor=_execute_event_cancel,
    ),
    "student.profile.get": ActionSpec(
        name="student.profile.get",
        title="查询我的学籍信息",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_student_profile,
    ),
    "student.score.list": ActionSpec(
        name="student.score.list",
        title="查询我的成绩",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_semester,
        executor=_execute_score_list,
    ),
    "student.progress.list": ActionSpec(
        name="student.progress.list",
        title="查询我的申请进度",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_progress_list,
    ),
    "student.deadline.list": ActionSpec(
        name="student.deadline.list",
        title="查询我的学业节点",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_deadline_list,
    ),
    "student.todo.list": ActionSpec(
        name="student.todo.list",
        title="查询我的待办",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_todo_list,
    ),
    "student.todo.update": ActionSpec(
        name="student.todo.update",
        title="更新我的待办",
        roles=frozenset({"student"}),
        fields={
            "todo_id": FieldSpec("待办编号", "要更新哪条待办？请提供待办编号。"),
            "status": FieldSpec("待办状态", "要标记为进行中、已完成还是取消？"),
        },
        write=True,
        confirm_fields=("todo_id", "status"),
        prepare=_prepare_todo_update,
        executor=_execute_todo_update,
    ),
    "student.notification.list": ActionSpec(
        name="student.notification.list",
        title="查询我的通知",
        roles=frozenset({"student"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_notification_list,
    ),
    "student.notification.read": ActionSpec(
        name="student.notification.read",
        title="标记通知已读",
        roles=frozenset({"student"}),
        fields={
            "notification_id": FieldSpec(
                "通知编号", "要标记哪条通知已读？请提供通知编号。"
            ),
        },
        write=True,
        confirm_fields=("notification_id",),
        prepare=_prepare_notification_read,
        executor=_execute_notification_read,
    ),
    "student.psych.log": ActionSpec(
        name="student.psych.log",
        title="记录情绪关怀",
        roles=frozenset({"student"}),
        fields={
            "emotion_tag": FieldSpec("情绪标签", "你现在的情绪可以怎样概括？"),
            "emotion_score": FieldSpec("情绪分数", "请用 0 到 100 给当前状态打分。"),
            "content": FieldSpec("情况摘要", "请简单说说发生了什么。"),
        },
        write=True,
        confirm_fields=("emotion_tag", "emotion_score", "content"),
        prepare=_prepare_psych,
        executor=_execute_psych_log,
    ),
    "employee.lead.list": ActionSpec(
        name="employee.lead.list",
        title="查询线索",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_lead_query,
        executor=_execute_lead_list,
    ),
    "employee.lead.get": ActionSpec(
        name="employee.lead.get",
        title="查看线索详情",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"lead_id": FieldSpec("线索编号", "要看哪条线索？请提供线索编号。")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_lead_get,
    ),
    "employee.lead.create": ActionSpec(
        name="employee.lead.create",
        title="新增线索",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "customer_name": FieldSpec("客户姓名", "客户怎么称呼？"),
            "contact_info": FieldSpec("联系方式", "请提供客户手机号或微信号。"),
        },
        write=True,
        confirm_fields=("customer_name", "contact_info"),
        prepare=_prepare_lead_create,
        executor=_execute_lead_create,
    ),
    "employee.lead.claim": ActionSpec(
        name="employee.lead.claim",
        title="认领线索",
        roles=frozenset({"employee", "manager", "team_leader"}),
        fields={
            "query": FieldSpec(
                "客户姓名或手机号",
                "要认领哪位客户的公共池线索？请提供客户姓名或手机号。",
            ),
        },
        write=True,
        confirm_fields=("customer_name", "contact_info"),
        prepare=_prepare_lead_claim,
        executor=_execute_lead_claim,
        resolve=resolve_lead_claim,
    ),
    "employee.lead.release": ActionSpec(
        name="employee.lead.release",
        title="退回线索",
        roles=frozenset({"employee", "manager", "team_leader"}),
        fields={"lead_id": FieldSpec("线索编号", "要把哪条线索退回公共池？")},
        write=True,
        confirm_fields=("lead_id",),
        prepare=_prepare_id,
        executor=_execute_lead_release,
    ),
    "employee.lead.update_status": ActionSpec(
        name="employee.lead.update_status",
        title="更新线索状态",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "lead_id": FieldSpec("线索编号", "要更新哪条线索？"),
            "status": FieldSpec(
                "线索状态", "要标记为 lost（已流失）吗？正常顺序是 new → qualified（已研判）→ "
                "contacting（正式沟通）→ signed（已签约），这些状态由研判、开始沟通或合同审核推进。"
            ),
        },
        write=True,
        confirm_fields=("lead_id", "status", "lost_reason"),
        prepare=_prepare_lead_update,
        executor=_execute_lead_update,
    ),
    "employee.lead.assign": ActionSpec(
        name="employee.lead.assign",
        title="指派线索负责人",
        roles=frozenset({"manager", "team_leader", "admin"}),
        fields={
            "lead_id": FieldSpec("线索编号", "要指派哪条线索？"),
            "owner_employee_id": FieldSpec(
                "负责人用户编号", "请提供新的负责人用户编号。"
            ),
        },
        write=True,
        confirm_fields=("lead_id", "owner_employee_id"),
        prepare=_prepare_lead_assign,
        executor=_execute_lead_assign,
    ),
    "employee.lead.update_remark": ActionSpec(
        name="employee.lead.update_remark",
        title="修改线索备注",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "lead_id": FieldSpec("线索编号", "要修改哪条线索的备注？"),
            "remark": FieldSpec("备注", "新的线索备注是什么？"),
        },
        write=True,
        confirm_fields=("lead_id", "remark"),
        prepare=_prepare_lead_remark,
        executor=_execute_lead_remark,
    ),
    "employee.lead.follow_up": ActionSpec(
        name="employee.lead.follow_up",
        title="记录线索跟进",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "lead_id": FieldSpec("线索编号", "这条跟进属于哪条线索？"),
            "content": FieldSpec("跟进内容", "请说明这次沟通结果。"),
        },
        write=True,
        confirm_fields=("lead_id", "content"),
        prepare=_prepare_lead_follow_up,
        executor=_execute_lead_follow_up,
    ),
    "employee.report.create": ActionSpec(
        name="employee.report.create",
        title="提交日报",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "raw_content": FieldSpec("日报内容", "今天完成了什么、有哪些风险和明日计划？"),
        },
        write=True,
        confirm_fields=("report_date", "raw_content"),
        prepare=_prepare_report_create,
        executor=_execute_report_create,
    ),
    "employee.report.list": ActionSpec(
        name="employee.report.list",
        title="查询日报",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_report_query,
        executor=_execute_report_list,
    ),
    "employee.report.get": ActionSpec(
        name="employee.report.get",
        title="查看日报详情",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"report_id": FieldSpec("日报编号", "要看哪一份日报？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_report_get,
    ),
    "employee.report.update": ActionSpec(
        name="employee.report.update",
        title="修订日报",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "report_id": FieldSpec("日报编号", "要修订哪一份日报？"),
            "content": FieldSpec("日报正文", "修订后的完整日报正文是什么？"),
        },
        write=True,
        confirm_fields=("report_id", "content"),
        prepare=_prepare_report_update,
        executor=_execute_report_update,
    ),
    "employee.report.history": ActionSpec(
        name="employee.report.history",
        title="查看日报历史",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"report_id": FieldSpec("日报编号", "要看哪一份日报的修订历史？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_report_history,
    ),
    "employee.report.reopen": ActionSpec(
        name="employee.report.reopen",
        title="退回日报允许修订",
        roles=frozenset({"manager", "admin"}),
        fields={"report_id": FieldSpec("日报编号", "要退回哪一份日报？")},
        write=True,
        confirm_fields=("report_id",),
        prepare=_prepare_id,
        executor=_execute_report_reopen,
    ),
    "employee.report.summary": ActionSpec(
        name="employee.report.summary",
        title="查询日报汇总",
        roles=frozenset({"manager", "admin"}),
        fields={
            "from_date": FieldSpec("开始日期", "汇总从哪一天开始？"),
            "to_date": FieldSpec("结束日期", "汇总到哪一天结束？"),
        },
        write=False,
        confirm_fields=(),
        prepare=_prepare_report_summary,
        executor=_execute_report_summary,
    ),
    "employee.smart_report.generate": ActionSpec(
        name="employee.smart_report.generate",
        title="生成智能报告",
        roles=frozenset({"manager", "admin"}),
        fields={
            "report_type": FieldSpec(
                "报告类型",
                "要生成 customer_ops、daily_summary、weekly_summary、psych_weekly 还是 complaint_weekly？",
            ),
        },
        write=True,
        confirm_fields=("report_type", "period_start", "period_end"),
        prepare=_prepare_smart_report,
        executor=_execute_smart_report_generate,
    ),
    "employee.smart_report.list": ActionSpec(
        name="employee.smart_report.list",
        title="查询智能报告",
        roles=frozenset({"manager", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_smart_report_query,
        executor=_execute_smart_report_list,
    ),
    "employee.smart_report.get": ActionSpec(
        name="employee.smart_report.get",
        title="查看智能报告",
        roles=frozenset({"manager", "admin"}),
        fields={"smart_report_id": FieldSpec("报告编号", "要看哪一份智能报告？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_smart_report_get,
    ),
    "employee.ticket.list": ActionSpec(
        name="employee.ticket.list",
        title="查询反馈工单",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_ticket_list,
    ),
    "employee.ticket.get": ActionSpec(
        name="employee.ticket.get",
        title="查看反馈工单",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"ticket_id": FieldSpec("工单编号", "要看哪张反馈工单？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_feedback_get,
    ),
    "employee.ticket.update": ActionSpec(
        name="employee.ticket.update",
        title="更新反馈工单",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"ticket_id": FieldSpec("工单编号", "要更新哪张反馈工单？")},
        write=True,
        confirm_fields=("ticket_id", "status", "priority", "assignee_id"),
        prepare=_prepare_ticket_update,
        executor=_execute_ticket_update,
    ),
    "employee.ticket.resolve": ActionSpec(
        name="employee.ticket.resolve",
        title="解决反馈工单",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "ticket_id": FieldSpec("工单编号", "要解决哪张反馈工单？"),
            "solution": FieldSpec("处理方案", "工单的处理结论和解决方案是什么？"),
        },
        write=True,
        confirm_fields=("ticket_id", "solution"),
        prepare=_prepare_ticket_resolve,
        executor=_execute_ticket_resolve,
    ),
    "employee.leave.list": ActionSpec(
        name="employee.leave.list",
        title="查询请假审批",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_employee_leave_list,
    ),
    "employee.leave.decide": ActionSpec(
        name="employee.leave.decide",
        title="审批请假申请",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "request_id": FieldSpec("请假申请编号", "要审批哪一条请假申请？"),
            "decision": FieldSpec("审批结果", "要批准还是驳回？"),
            "comment": FieldSpec("审批意见", "请提供审批意见。"),
        },
        write=True,
        confirm_fields=("request_id", "decision", "comment"),
        prepare=_prepare_leave_decision,
        executor=_execute_leave_decision,
    ),
    "employee.score.list": ActionSpec(
        name="employee.score.list",
        title="查询学生成绩",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"student_id": FieldSpec("学生编号", "要查询哪位学生的成绩？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_score_query,
        executor=_execute_score_list,
    ),
    "employee.score.create": ActionSpec(
        name="employee.score.create",
        title="录入学生成绩",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "student_id": FieldSpec("学生编号", "要给哪位学生录入成绩？"),
            "course_name": FieldSpec("课程名称", "课程名称是什么？"),
            "score": FieldSpec("成绩", "这门课的成绩是多少？"),
            "semester": FieldSpec("学期", "这是哪个学期？"),
        },
        write=True,
        confirm_fields=("student_id", "course_name", "score", "semester"),
        prepare=_prepare_score_create,
        executor=_execute_score_create,
    ),
    "employee.score.update": ActionSpec(
        name="employee.score.update",
        title="修改学生成绩",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"score_id": FieldSpec("成绩编号", "要修改哪条成绩记录？")},
        write=True,
        confirm_fields=("score_id", "score", "credit"),
        prepare=_prepare_score_update,
        executor=_execute_score_update,
    ),
    "employee.psych_alert.list": ActionSpec(
        name="employee.psych_alert.list",
        title="查询心理预警",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_psych_alert_query,
        executor=_execute_psych_alert_list,
    ),
    "employee.psych_alert.update": ActionSpec(
        name="employee.psych_alert.update",
        title="处置心理预警",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "alert_id": FieldSpec("预警编号", "要处置哪一条心理预警？"),
            "status": FieldSpec(
                "预警状态", "要标记为 following、resolved 还是 dismissed？"
            ),
            "follow_record": FieldSpec("跟进记录", "请说明本次跟进情况。"),
        },
        write=True,
        confirm_fields=("alert_id", "status", "follow_record"),
        prepare=_prepare_psych_alert_update,
        executor=_execute_psych_alert_update,
    ),
    "employee.psych_profile.get": ActionSpec(
        name="employee.psych_profile.get",
        title="查看学生关怀档案",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={"student_id": FieldSpec("学生编号", "要查看哪位学生的关怀档案？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_psych_profile,
        executor=_execute_psych_profile,
    ),
    "employee.todo.list": ActionSpec(
        name="employee.todo.list",
        title="查询我的待办",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_todo_list,
    ),
    "employee.todo.update": ActionSpec(
        name="employee.todo.update",
        title="更新我的待办",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "todo_id": FieldSpec("待办编号", "要更新哪条待办？"),
            "status": FieldSpec(
                "待办状态", "要改为 pending、in_progress、done 还是 cancelled？"
            ),
        },
        write=True,
        confirm_fields=("todo_id", "status"),
        prepare=_prepare_todo_update,
        executor=_execute_todo_update,
    ),
    "employee.notification.list": ActionSpec(
        name="employee.notification.list",
        title="查询我的通知",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_notification_list,
    ),
    "employee.notification.read": ActionSpec(
        name="employee.notification.read",
        title="标记通知已读",
        roles=frozenset({"employee", "manager", "team_leader", "admin"}),
        fields={
            "notification_id": FieldSpec("通知编号", "要标记哪条通知已读？")
        },
        write=True,
        confirm_fields=("notification_id",),
        prepare=_prepare_notification_read,
        executor=_execute_notification_read,
    ),
    "admin.user.list": ActionSpec(
        name="admin.user.list",
        title="查询用户",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_admin_user_query,
        executor=_execute_admin_user_list,
    ),
    "admin.user.create": ActionSpec(
        name="admin.user.create",
        title="创建用户",
        roles=frozenset({"admin"}),
        fields={
            "username": FieldSpec("登录名", "新用户的登录名是什么？"),
            "real_name": FieldSpec("姓名", "新用户的姓名是什么？"),
            "user_type": FieldSpec(
                "用户类型", "这是 student、employee 还是 admin 用户？"
            ),
            "role_code": FieldSpec(
                "角色",
                "角色是 admin、employee、manager、team_leader 还是 student？",
            ),
        },
        write=True,
        confirm_fields=(
            "username",
            "real_name",
            "user_type",
            "role_code",
            "department",
            "contact_info",
        ),
        prepare=_prepare_admin_user_create,
        executor=_execute_admin_user_create,
    ),
    "admin.user.update": ActionSpec(
        name="admin.user.update",
        title="修改用户",
        roles=frozenset({"admin"}),
        fields={"user_id": FieldSpec("用户编号", "要修改哪一位用户？")},
        write=True,
        confirm_fields=(
            "user_id",
            "real_name",
            "role_code",
            "department",
            "contact_info",
            "status",
        ),
        prepare=_prepare_admin_user_update,
        executor=_execute_admin_user_update,
    ),
    "admin.user.reset_password": ActionSpec(
        name="admin.user.reset_password",
        title="重置用户密码",
        roles=frozenset({"admin"}),
        fields={"user_id": FieldSpec("用户编号", "要重置哪一位用户的密码？")},
        write=True,
        confirm_fields=("user_id",),
        prepare=_prepare_admin_password_reset,
        executor=_execute_admin_password_reset,
    ),
    "admin.organization.list": ActionSpec(
        name="admin.organization.list",
        title="查询组织",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_organization_list,
    ),
    "admin.organization.tree": ActionSpec(
        name="admin.organization.tree",
        title="查询组织树",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_status,
        executor=_execute_organization_tree,
    ),
    "admin.organization.create": ActionSpec(
        name="admin.organization.create",
        title="创建组织",
        roles=frozenset({"admin"}),
        fields={
            "org_name": FieldSpec("组织名称", "新组织叫什么？"),
            "org_level": FieldSpec("组织层级", "组织层级是 1、2 还是 3？"),
        },
        write=True,
        confirm_fields=(
            "org_name",
            "org_level",
            "parent_id",
            "manager_id",
            "sort_order",
        ),
        prepare=_prepare_organization_create,
        executor=_execute_organization_create,
    ),
    "admin.organization.update": ActionSpec(
        name="admin.organization.update",
        title="修改组织",
        roles=frozenset({"admin"}),
        fields={"org_id": FieldSpec("组织编号", "要修改哪个组织？")},
        write=True,
        confirm_fields=(
            "org_id",
            "org_name",
            "parent_id",
            "manager_id",
            "sort_order",
            "status",
        ),
        prepare=_prepare_organization_update,
        executor=_execute_organization_update,
    ),
    "admin.course.list": ActionSpec(
        name="admin.course.list",
        title="查询课程",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_course_query,
        executor=_execute_course_list,
    ),
    "admin.course.get": ActionSpec(
        name="admin.course.get",
        title="查看课程详情",
        roles=frozenset({"admin"}),
        fields={"course_id": FieldSpec("课程编号", "要看哪门课程？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_course_get,
    ),
    "admin.course.create": ActionSpec(
        name="admin.course.create",
        title="创建课程",
        roles=frozenset({"admin"}),
        fields={
            "project_name": FieldSpec("课程名称", "新课程的名称是什么？")
        },
        write=True,
        confirm_fields=(
            "project_name",
            "category",
            "description",
            "target_audience",
            "price",
            "duration",
            "tags",
        ),
        prepare=_prepare_course_create,
        executor=_execute_course_create,
    ),
    "admin.course.update": ActionSpec(
        name="admin.course.update",
        title="修改课程",
        roles=frozenset({"admin"}),
        fields={"course_id": FieldSpec("课程编号", "要修改哪门课程？")},
        write=True,
        confirm_fields=(
            "course_id",
            "project_name",
            "category",
            "description",
            "target_audience",
            "price",
            "duration",
            "tags",
            "status",
        ),
        prepare=_prepare_course_update,
        executor=_execute_course_update,
    ),
    "admin.course.take_down": ActionSpec(
        name="admin.course.take_down",
        title="下架课程",
        roles=frozenset({"admin"}),
        fields={"course_id": FieldSpec("课程编号", "要下架哪门课程？")},
        write=True,
        confirm_fields=("course_id",),
        prepare=_prepare_id,
        executor=_execute_course_take_down,
    ),
    "admin.event.list": ActionSpec(
        name="admin.event.list",
        title="查询活动",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_event_query,
        executor=_execute_event_admin_list,
    ),
    "admin.event.get": ActionSpec(
        name="admin.event.get",
        title="查看活动详情",
        roles=frozenset({"admin"}),
        fields={"event_id": FieldSpec("活动编号", "要看哪场活动？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_id,
        executor=_execute_event_admin_get,
    ),
    "admin.event.create": ActionSpec(
        name="admin.event.create",
        title="创建活动",
        roles=frozenset({"admin"}),
        fields={
            "event_name": FieldSpec("活动名称", "新活动叫什么？"),
            "event_type": FieldSpec(
                "活动类型", "这是 online、offline 还是 hybrid 活动？"
            ),
            "start_time": FieldSpec("开始时间", "活动从哪一天几点开始？"),
        },
        write=True,
        confirm_fields=(
            "event_name",
            "event_type",
            "description",
            "start_time",
            "end_time",
            "location",
            "max_participants",
            "status",
        ),
        prepare=_prepare_event_create,
        executor=_execute_event_create,
    ),
    "admin.event.update": ActionSpec(
        name="admin.event.update",
        title="修改活动",
        roles=frozenset({"admin"}),
        fields={"event_id": FieldSpec("活动编号", "要修改哪场活动？")},
        write=True,
        confirm_fields=(
            "event_id",
            "event_name",
            "event_type",
            "description",
            "start_time",
            "end_time",
            "location",
            "max_participants",
            "status",
        ),
        prepare=_prepare_event_update,
        executor=_execute_event_update,
    ),
    "admin.event.registration.list": ActionSpec(
        name="admin.event.registration.list",
        title="查询活动报名",
        roles=frozenset({"admin"}),
        fields={"event_id": FieldSpec("活动编号", "要查看哪场活动的报名？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_event_registration_query,
        executor=_execute_event_registration_list,
    ),
    "admin.event.registration.update": ActionSpec(
        name="admin.event.registration.update",
        title="审核或修改活动报名",
        roles=frozenset({"admin"}),
        fields={
            "registration_id": FieldSpec("报名编号", "要修改哪一条报名？"),
            "status": FieldSpec(
                "报名状态", "改为 registered、attended、cancelled 还是 no_show？"
            ),
        },
        write=True,
        confirm_fields=("registration_id", "status", "remark"),
        prepare=_prepare_event_registration_update,
        executor=_execute_event_registration_update,
    ),
    "admin.event.checkin.get": ActionSpec(
        name="admin.event.checkin.get",
        title="查看活动签到配置",
        roles=frozenset({"admin"}),
        fields={"event_id": FieldSpec("活动编号", "要查看哪场活动的签到配置？")},
        write=False,
        confirm_fields=(),
        prepare=_prepare_event_checkin_query,
        executor=_execute_event_checkin_get,
    ),
    "admin.event.checkin.update": ActionSpec(
        name="admin.event.checkin.update",
        title="更新活动签到配置",
        roles=frozenset({"admin"}),
        fields={
            "event_id": FieldSpec("活动编号", "要设置哪场活动的签到？"),
            "enabled": FieldSpec("启用签到", "要开启还是关闭现场签到？"),
        },
        write=True,
        confirm_fields=("event_id", "enabled", "rotate"),
        prepare=_prepare_event_checkin_update,
        executor=_execute_event_checkin_update,
    ),
    "admin.audit.list": ActionSpec(
        name="admin.audit.list",
        title="查询审计日志",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_audit_log_query,
        executor=_execute_audit_log_list,
    ),
    "admin.chat.usage": ActionSpec(
        name="admin.chat.usage",
        title="查询对话用量",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_chat_usage,
        executor=_execute_chat_usage,
    ),
    "admin.answer_cache.stats": ActionSpec(
        name="admin.answer_cache.stats",
        title="查询知识问答缓存统计",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_answer_cache_stats,
        executor=_execute_answer_cache_stats,
    ),
    "admin.answer_cache.invalidate_scope": ActionSpec(
        name="admin.answer_cache.invalidate_scope",
        title="按范围和知识域清理知识问答缓存",
        roles=frozenset({"admin"}),
        fields={
            "channel": FieldSpec(
                "频道", "要清理 site、student 还是 employee 频道的缓存？"
            ),
        },
        write=True,
        confirm_fields=("channel", "access_scope", "knowledge_domain"),
        prepare=_prepare_answer_cache_scope_invalidate,
        executor=_execute_answer_cache_scope_invalidate,
    ),
    "admin.answer_cache.invalidate_entry": ActionSpec(
        name="admin.answer_cache.invalidate_entry",
        title="清理单条知识问答缓存",
        roles=frozenset({"admin"}),
        fields={
            "cache_key": FieldSpec(
                "缓存键", "请提供要失效的 64 位缓存键。"
            ),
        },
        write=True,
        confirm_fields=("cache_key",),
        prepare=_prepare_answer_cache_entry_invalidate,
        executor=_execute_answer_cache_entry_invalidate,
    ),
    "admin.quality.metrics": ActionSpec(
        name="admin.quality.metrics",
        title="查询对话质量指标",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_quality_metrics,
        executor=_execute_quality_metrics,
    ),
    "student.answer.feedback": ActionSpec(
        name="student.answer.feedback",
        title="评价本次 AI 回答",
        roles=frozenset({"student"}),
        fields={
            "rating": FieldSpec("评分", "这条回答你打 1 到 5 分？"),
        },
        write=True,
        confirm_fields=("rating", "comment"),
        prepare=_prepare_answer_feedback,
        executor=_execute_answer_feedback,
    ),
    "employee.answer.feedback": ActionSpec(
        name="employee.answer.feedback",
        title="评价本次 AI 回答",
        roles=frozenset({"employee", "manager", "team_leader"}),
        fields={
            "rating": FieldSpec("评分", "这条回答你打 1 到 5 分？"),
        },
        write=True,
        confirm_fields=("rating", "comment"),
        prepare=_prepare_answer_feedback,
        executor=_execute_answer_feedback,
    ),
    "admin.answer.feedback": ActionSpec(
        name="admin.answer.feedback",
        title="评价本次 AI 回答",
        roles=frozenset({"admin"}),
        fields={
            "rating": FieldSpec("评分", "这条回答你打 1 到 5 分？"),
        },
        write=True,
        confirm_fields=("rating", "comment"),
        prepare=_prepare_answer_feedback,
        executor=_execute_answer_feedback,
    ),
    "admin.quality.feedback.list": ActionSpec(
        name="admin.quality.feedback.list",
        title="查询低分或未解决的对话反馈",
        roles=frozenset({"admin"}),
        fields={},
        write=False,
        confirm_fields=(),
        prepare=_prepare_quality_feedback_query,
        executor=_execute_quality_feedback_list,
    ),
    "admin.quality.feedback.update": ActionSpec(
        name="admin.quality.feedback.update",
        title="处置对话质量反馈",
        roles=frozenset({"admin"}),
        fields={
            "feedback_id": FieldSpec("反馈编号", "要处置哪一条问答反馈？"),
            "status": FieldSpec(
                "处理状态", "要标记为 open、reviewed 还是 resolved？"
            ),
        },
        write=True,
        confirm_fields=("feedback_id", "status", "resolution_note"),
        prepare=_prepare_quality_feedback_update,
        executor=_execute_quality_feedback_update,
    ),
}


def get_spec(action: str, actor: CurrentUser) -> ActionSpec:
    spec = SPECS.get(action)
    if spec is None:
        raise AppError("UNSUPPORTED_ACTION", 400, "不支持这项对话操作")
    if actor.role_code not in spec.roles:
        raise AppError("FORBIDDEN", 403, "当前账号无权执行这项操作")
    return spec


def normalize(spec: ActionSpec, parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    return spec.prepare(parameters)


def confirmation_text(spec: ActionSpec, parameters: dict[str, Any]) -> str:
    if spec.name == "employee.lead.claim":
        source = _LEAD_SOURCE_LABELS.get(
            str(parameters.get("source_channel") or ""),
            parameters.get("source_channel") or "未登记",
        )
        customer = parameters.get("customer_name") or "未登记"
        return (
            "请确认是否认领公共池线索：\n"
            f"- 客户：{customer}\n"
            f"- 联系方式：{_mask_claim_contact(parameters.get('contact_info'))}\n"
            f"- 来源：{source}"
        )
    if spec.name == "student.leave.create":
        leave_type = LEAVE_TYPE_LABELS.get(str(parameters.get("leave_type")), parameters.get("leave_type"))
        return (
            "请确认是否提交请假申请：\n"
            f"- 类型：{leave_type}\n"
            f"- 开始：{parameters.get('start_time')}\n"
            f"- 结束：{parameters.get('end_time')}\n"
            f"- 原因：{parameters.get('reason')}"
        )
    if spec.name == "student.feedback.create":
        return (
            "请确认是否提交反馈工单：\n"
            f"- 类型：{parameters.get('ticket_type')}\n"
            f"- 标题：{parameters.get('title')}\n"
            f"- 内容：{parameters.get('content')}"
        )
    if spec.name == "student.feedback.rate":
        return (
            "请确认是否提交反馈评价：\n"
            f"- 工单编号：#{parameters.get('ticket_id')}\n"
            f"- 满意度：{parameters.get('satisfaction')} 星"
        )
    if spec.name == "student.event.register":
        return (
            "请确认是否报名活动：\n"
            f"- 活动编号：#{parameters.get('event_id')}\n"
            f"- 姓名：{parameters.get('customer_name')}\n"
            f"- 联系方式：{parameters.get('contact_info')}"
        )
    if spec.name == "student.event.cancel_registration":
        return f"请确认是否取消报名 #{parameters.get('registration_id')}。"
    if spec.name == "student.todo.update":
        return (
            "请确认是否更新待办：\n"
            f"- 待办编号：#{parameters.get('todo_id')}\n"
            f"- 新状态：{parameters.get('status')}"
        )
    if spec.name == "student.notification.read":
        return f"请确认是否把通知 #{parameters.get('notification_id')} 标记为已读。"
    if spec.name == "student.psych.log":
        return (
            "请确认是否记录这次情绪状态：\n"
            f"- 情绪：{parameters.get('emotion_tag')}\n"
            f"- 分数：{parameters.get('emotion_score')}\n"
            f"- 摘要：{parameters.get('content')}"
        )
    option_labels = {
        "report_date": "日报日期",
        "status": "状态",
        "priority": "优先级",
        "assignee_id": "处理人编号",
        "period_start": "统计开始日期",
        "period_end": "统计结束日期",
        "credit": "学分",
        "follow_type": "跟进方式",
        "next_plan": "下一步计划",
        "teacher_id": "负责老师编号",
        "lost_reason": "流失原因",
        "user_type": "用户类型",
        "role_code": "角色",
        "department": "部门",
        "contact_info": "联系方式",
        "enabled": "启用签到",
        "rotate": "轮换签到码",
        "event_type": "活动类型",
        "category": "课程分类",
        "description": "说明",
        "target_audience": "目标人群",
        "price": "价格",
        "duration": "课程时长",
        "tags": "标签",
        "access_scope": "权限范围",
        "knowledge_domain": "知识域",
        "resolution_note": "处理说明",
    }
    details = []
    for name in spec.confirm_fields:
        value = parameters.get(name)
        if not required(value):
            continue
        label = spec.fields[name].label if name in spec.fields else option_labels.get(name, name)
        details.append(f"- {label}：{value}")
    if details:
        return f"请确认是否执行「{spec.title}」：\n" + "\n".join(details)
    return f"请确认是否执行「{spec.title}」。"
