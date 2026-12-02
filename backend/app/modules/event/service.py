import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import rate_limit, sorting
from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.lead import repository as lead_repository
from app.modules.lead.service import _normalize_contact, lead_out
from app.modules.event import repository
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
    EventUpdateRequest,
    EventWriteRequest,
    Registration,
    RegistrationCreateRequest,
    RegistrationPage,
    RegistrationUpdateRequest,
)

_CST = timezone(timedelta(hours=8))
_EVENT_TRANSITIONS: dict[str, set[str]] = {
    "upcoming": {"ongoing"},
    "ongoing": {"ended"},
    "ended": set(),
    "cancelled": set(),
}
_REGISTRATION_TRANSITIONS: dict[str, set[str]] = {
    "registered": {"attended", "cancelled", "no_show"},
    "cancelled": {"registered"},
    "attended": set(),
    "no_show": set(),
}


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _to_cst(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value.astimezone(_CST)


def _to_db_time(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(_CST).replace(tzinfo=None)


def _event_not_found() -> AppError:
    return AppError("EVENT_NOT_FOUND", 404, "活动不存在")


def _registration_not_found() -> AppError:
    return AppError("REGISTRATION_NOT_FOUND", 404, "报名记录不存在")


def _event_out(row) -> Event:
    data = dict(row)
    for key in ("start_time", "end_time"):
        data[key] = _to_cst(data.get(key))
    return Event.model_validate(data)


def _registration_out(row) -> Registration:
    data = dict(row)
    data["create_time"] = _to_cst(data["create_time"])
    return Registration.model_validate(data)


def _validate_times(start: datetime, end: datetime | None) -> None:
    if end is not None and start >= end:
        raise AppError("INVALID_REQUEST", 400, "开始时间必须早于结束时间")


def _check_event_transition(current: str, target: str) -> None:
    allowed = set(_EVENT_TRANSITIONS.get(current, set()))
    if current not in ("ended", "cancelled"):
        allowed.add("cancelled")
    if target not in allowed:
        raise AppError("INVALID_STATUS_TRANSITION", 400,
                       f"不允许从 {current} 流转到 {target}",
                       {"from": current, "to": target})


def list_events(
    db: Session,
    *,
    status: str | None,
    event_type: str | None,
    page: int,
    page_size: int,
    sort: str | None = None,
) -> EventPage:
    conditions = []
    if status is not None:
        conditions.append(repository.event_lecture.c.status == status)
    if event_type is not None:
        conditions.append(repository.event_lecture.c.event_type == event_type)
    total = repository.count_events(db, conditions)
    order = sorting.parse_sort(sort, ("start_time", "create_time"))
    rows = repository.list_events(db, conditions, (page - 1) * page_size, page_size,
                                  sort=order)
    return EventPage(page=page, page_size=page_size, total=total,
                     items=[_event_out(row) for row in rows])


def get_event(db: Session, event_id: int) -> Event:
    row = repository.get_event(db, event_id)
    if row is None:
        raise _event_not_found()
    return _event_out(row)


def create_event(db: Session, body: EventWriteRequest) -> Event:
    status = body.status or "upcoming"
    start = _to_db_time(body.start_time)
    end = _to_db_time(body.end_time)
    _validate_times(start, end)
    if status == "upcoming" and start < _now():
        raise AppError("INVALID_REQUEST", 400, "开始时间已过的活动不能新建为 upcoming")

    now = _now()
    event_id = repository.insert_event(db, {
        "event_name": body.event_name,
        "event_type": body.event_type,
        "description": body.description,
        "start_time": start,
        "end_time": end,
        "location": body.location,
        "max_participants": body.max_participants,
        "current_participants": 0,
        "status": status,
        "create_time": now,
        "update_time": now,
    })
    db.commit()
    return _event_out(repository.get_event(db, event_id))


def update_event(db: Session, event_id: int, body: EventUpdateRequest) -> Event:
    row = repository.get_event(db, event_id)
    if row is None:
        raise _event_not_found()
    if row["status"] == "ended":
        raise AppError("INVALID_REQUEST", 400, "已结束活动不可修改")

    values = body.model_dump(exclude_unset=True)
    for field in ("event_name", "event_type", "start_time", "status"):
        if field in values and values[field] is None:
            raise AppError("INVALID_REQUEST", 400, "字段不能为空", {"field": field})
    target = values.get("status")
    if target is not None and target != row["status"]:
        _check_event_transition(row["status"], target)

    start = _to_db_time(values["start_time"]) if "start_time" in values else row["start_time"]
    if "end_time" in values:
        end = _to_db_time(values["end_time"])
    else:
        end = row["end_time"]
    _validate_times(start, end)

    values["start_time"] = start
    values["end_time"] = end
    values["update_time"] = _now()
    repository.update_event(db, event_id, values)
    db.commit()
    return _event_out(repository.get_event(db, event_id))


def list_registrations(db: Session, event_id: int, page: int,
                       page_size: int, *, sort: str | None = None) -> RegistrationPage:
    if repository.get_event(db, event_id) is None:
        raise _event_not_found()
    total = repository.count_registrations(db, event_id)
    order = sorting.parse_sort(sort, ("create_time", "status"))
    rows = repository.list_registrations(db, event_id, (page - 1) * page_size, page_size,
                                         sort=order)
    return RegistrationPage(page=page, page_size=page_size, total=total,
                            items=[_registration_out(row) for row in rows])


def _ensure_lead(db: Session, event, customer_name: str, contact_info: str,
                 normalized: str, now: datetime) -> None:
    """报名与现场签到共用：已有线索只刷新联系时间，否则新建线索。"""
    if repository.find_lead_by_contact(db, normalized) is not None:
        repository.touch_lead(db, normalized, now)
        return
    lead_values = {
        "customer_name": customer_name,
        "contact_info": contact_info,
        "status": "new",
        "source_channel": "event",
        "owner_employee_id": None,
        "pool_since": now,
        "remark": f"报名活动：{event['event_name']}（{event['start_time']:%Y-%m-%d %H:%M}）",
        "create_time": now,
        "update_time": now,
    }
    try:
        with db.begin_nested():
            repository.insert_lead(db, lead_values)
    except IntegrityError:
        if not repository.touch_lead(db, normalized, now):
            raise


def register_for_event(db: Session, event_id: int, body: RegistrationCreateRequest,
                       *, actor: CurrentUser | None = None) -> Registration:
    event = repository.get_event(db, event_id, lock=True)
    if event is None:
        raise _event_not_found()
    if event["status"] not in ("upcoming", "ongoing"):
        raise AppError("EVENT_CLOSED", 409, "活动已结束或已取消，无法报名")

    # 学生从账号取姓名和联系方式，忽略请求体；其余场景维持原逻辑。
    student = actor is not None and actor.user_type == "student"
    if student:
        profile = repository.get_user_profile(db, actor.id)
        customer_name = (profile["real_name"] if profile else actor.real_name).strip()
        contact_info = ((profile["contact_info"] if profile else None) or "").strip()
    else:
        customer_name = (body.customer_name or "").strip()
        if not customer_name:
            raise AppError("INVALID_REQUEST", 400, "姓名不能为空")
        contact_info = (body.contact_info or "").strip()
    normalized = _normalize_contact(contact_info)
    if not normalized:
        if student:
            raise AppError("CONTACT_REQUIRED", 400,
                           "账号缺少联系方式，请先补充手机号后再报名",
                           {"action": "update_contact"})
        raise AppError("INVALID_REQUEST", 400, "联系方式不能为空")

    contact_hash = None
    if body.user_id is not None:
        existing = repository.find_registration_by_user(db, event_id, body.user_id)
        if existing is not None:
            if student and existing["status"] == "cancelled":
                # 取消时释放过名额，恢复时重新占位；唯一键不允许插入新行。
                if not repository.try_increment_participants(db, event_id):
                    raise AppError("EVENT_FULL", 409, "活动名额已满")
                repository.update_registration(db, int(existing["id"]),
                                               {"status": "registered"})
                db.commit()
                return _registration_out(
                    repository.get_registration(db, int(existing["id"])))
            raise AppError("ALREADY_REGISTERED", 409, "该用户已报名此活动")
    else:
        contact_hash = hashlib.sha256(normalized.encode()).hexdigest()
        if repository.find_registration_by_hash(db, event_id, contact_hash) is not None:
            raise AppError("ALREADY_REGISTERED", 409, "该联系方式已报名此活动")

    if not repository.try_increment_participants(db, event_id):
        raise AppError("EVENT_FULL", 409, "活动名额已满")

    now = _now()
    try:
        registration_id = repository.insert_registration(db, {
            "event_id": event_id,
            "user_id": body.user_id,
            "customer_name": customer_name,
            "contact_info": contact_info,
            "contact_hash": contact_hash,
            "status": "registered",
            "remark": body.remark,
            "create_time": now,
        })
    except IntegrityError:
        db.rollback()
        raise AppError("ALREADY_REGISTERED", 409, "已报名此活动") from None

    if not student:
        _ensure_lead(db, event, customer_name, contact_info, normalized, now)
    db.commit()
    return _registration_out(repository.get_registration(db, registration_id))


def list_my_registrations(db: Session, user: CurrentUser) -> list[Registration]:
    return [_registration_out(row)
            for row in repository.list_registrations_by_user(db, user.id)]


def _can_manage(user: CurrentUser, registration) -> bool:
    if user.user_type in ("employee", "admin"):
        return True
    return (registration["user_id"] is not None
            and int(registration["user_id"]) == user.id)


def update_registration(db: Session, user: CurrentUser, registration_id: int,
                        body: RegistrationUpdateRequest) -> Registration:
    row = repository.get_registration(db, registration_id, lock=True)
    if row is None:
        raise _registration_not_found()
    if not _can_manage(user, row):
        raise AppError("FORBIDDEN", 403, "仅员工或报名本人可操作")

    current = row["status"]
    target = body.status
    if target != current:
        if target not in _REGISTRATION_TRANSITIONS.get(current, set()):
            raise AppError("INVALID_STATUS_TRANSITION", 400,
                           f"不允许从 {current} 流转到 {target}",
                           {"from": current, "to": target})
        if target == "cancelled":
            repository.decrement_participants(db, int(row["event_id"]))
        elif target == "registered" and current == "cancelled":
            event = repository.get_event(db, int(row["event_id"]), lock=True)
            if event["status"] not in ("upcoming", "ongoing"):
                raise AppError("EVENT_CLOSED", 409, "活动已结束或已取消，无法恢复报名")
            if not repository.try_increment_participants(db, int(row["event_id"])):
                raise AppError("EVENT_FULL", 409, "活动名额已满")

    values = {"status": target}
    if "remark" in body.model_fields_set:
        values["remark"] = body.remark
    repository.update_registration(db, registration_id, values)
    db.commit()
    return _registration_out(repository.get_registration(db, registration_id))


def register_from_chat(db: Session, body: AiRegistrationRequest) -> AiRegistrationResponse:
    registration = register_for_event(db, body.event_id, RegistrationCreateRequest(
        customer_name=body.customer_name, contact_info=body.contact_info,
        remark=f"Dify 会话 {body.chat_session_id}" if body.chat_session_id else None,
    ))
    normalized = _normalize_contact(registration.contact_info)
    lead_id = repository.find_lead_by_contact(db, normalized)
    row = lead_repository.get_lead(db, lead_id)
    return AiRegistrationResponse(registration=registration, lead=lead_out(row))


def _checkin_state(db: Session, row) -> EventCheckinState:
    return EventCheckinState(
        enabled=bool(row["checkin_enabled"]),
        code=row["checkin_code"],
        updated_time=_to_cst(row["update_time"]),
        attended_count=repository.count_attended(db, int(row["id"])),
    )


def get_checkin_state(db: Session, event_id: int) -> EventCheckinState:
    row = repository.get_event(db, event_id)
    if row is None:
        raise _event_not_found()
    return _checkin_state(db, row)


def update_checkin_state(db: Session, event_id: int,
                         body: EventCheckinUpdateRequest) -> EventCheckinState:
    row = repository.get_event(db, event_id, lock=True)
    if row is None:
        raise _event_not_found()
    code = row["checkin_code"]
    if body.rotate or not code:
        code = token_urlsafe(16)  # 22 位 URL 安全字符，满足至少 16 位
    repository.update_event(db, event_id, {
        "checkin_code": code,
        "checkin_enabled": 1 if body.enabled else 0,
        "update_time": _now(),
    })
    db.commit()
    return _checkin_state(db, repository.get_event(db, event_id))


def _verify_checkin_code(event, code: str | None) -> None:
    expected = event["checkin_code"]
    if not code or not expected or not hmac.compare_digest(code.encode(), expected.encode()):
        raise AppError("INVALID_CHECKIN_CODE", 400, "签到码无效")


def _checkin_closed_reason(event) -> str | None:
    """可签到时返回 None，否则返回给访客看的关闭原因。"""
    if event["status"] == "cancelled":
        return "活动已取消"
    if event["status"] == "ended":
        return "活动已结束"
    if not event["checkin_enabled"]:
        return "签到未开启"
    start = event["start_time"]
    end = event["end_time"] or start + timedelta(hours=6)
    now = _now()
    if now < start - timedelta(hours=2):
        return "签到尚未开始"
    if now > end:
        return "签到已结束"
    return None


def get_checkin_info(db: Session, event_id: int, code: str | None) -> EventCheckinInfo:
    event = repository.get_event(db, event_id)
    if event is None:
        raise _event_not_found()
    _verify_checkin_code(event, code)
    reason = _checkin_closed_reason(event)
    return EventCheckinInfo(
        event_name=event["event_name"],
        start_time=_to_cst(event["start_time"]),
        end_time=_to_cst(event["end_time"]),
        location=event["location"],
        open=reason is None,
        reason=reason,
    )


def _find_registration(db: Session, event_id: int, normalized: str):
    contact_hash = hashlib.sha256(normalized.encode()).hexdigest()
    row = repository.get_registration_by_hash(db, event_id, contact_hash)
    if row is not None:
        return row
    # 登录用户报名没有 contact_hash，按归一化后的 contact_info 兜底匹配。
    matches = [item for item in repository.list_registration_contacts(db, event_id)
               if _normalize_contact(item["contact_info"]) == normalized]
    if not matches:
        return None
    # 同一联系方式有多条记录时优先返回已签到的那条。
    priority = {"attended": 0, "registered": 1, "cancelled": 2}
    matches.sort(key=lambda item: (priority.get(item["status"], 3), -int(item["id"])))
    return matches[0]


def _mark_attended(db: Session, event_id: int, row) -> EventCheckinResult:
    if row["status"] == "attended":
        return EventCheckinResult(registration_id=int(row["id"]), status="attended",
                                  already_checked_in=True)
    if row["status"] == "cancelled":
        # 取消时释放过名额，签到到场重新占用。
        if not repository.try_increment_participants(db, event_id):
            raise AppError("EVENT_FULL", 409, "活动名额已满")
    repository.update_registration(db, int(row["id"]), {"status": "attended"})
    return EventCheckinResult(registration_id=int(row["id"]), status="attended",
                              already_checked_in=False)


def check_in(db: Session, event_id: int, body: EventCheckinRequest, *,
             client_ip: str) -> EventCheckinResult:
    contact_info = body.contact.strip()
    normalized = _normalize_contact(contact_info)
    if not normalized:
        raise AppError("INVALID_REQUEST", 400, "联系方式不能为空")

    if not rate_limit.allow(f"checkin:ip:{client_ip}", 10):
        raise AppError("RATE_LIMITED", 429, "签到请求过于频繁，请稍后再试")
    if not rate_limit.allow(f"checkin:event:{event_id}:{normalized}", 3):
        raise AppError("RATE_LIMITED", 429, "该联系方式尝试过于频繁，请稍后再试")

    event = repository.get_event(db, event_id, lock=True)
    if event is None:
        raise _event_not_found()
    _verify_checkin_code(event, body.code)
    reason = _checkin_closed_reason(event)
    if reason is not None:
        raise AppError("CHECKIN_CLOSED", 403, reason, {"reason": reason})

    row = _find_registration(db, event_id, normalized)
    if row is not None:
        result = _mark_attended(db, event_id, row)
        db.commit()
        return result

    customer_name = (body.customer_name or "").strip()
    if not customer_name:
        raise AppError("REGISTRATION_NOT_FOUND", 404, "未找到报名记录，请补充姓名后再签到")

    if not repository.try_increment_participants(db, event_id):
        raise AppError("EVENT_FULL", 409, "活动名额已满")
    now = _now()
    contact_hash = hashlib.sha256(normalized.encode()).hexdigest()
    try:
        registration_id = repository.insert_registration(db, {
            "event_id": event_id,
            "user_id": None,
            "customer_name": customer_name,
            "contact_info": contact_info,
            "contact_hash": contact_hash,
            "status": "attended",
            "remark": "现场签到",
            "create_time": now,
        })
    except IntegrityError:
        db.rollback()
        row = _find_registration(db, event_id, normalized)
        if row is None:
            raise
        result = _mark_attended(db, event_id, row)
        db.commit()
        return result
    _ensure_lead(db, event, customer_name, contact_info, normalized, now)
    db.commit()
    return EventCheckinResult(registration_id=registration_id, status="attended",
                              already_checked_in=False)
