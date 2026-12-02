import json
import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import false, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import sorting
from app.core.errors import AppError
from app.core.security import hash_password
from app.modules.auth.schemas import CurrentUser
from app.modules.file.service import accessible as accessible_file
from app.modules.lead import ai, repository
from app.modules.lead.schemas import (
    AiLeadUpsertRequest,
    ContractList,
    ContractReviewRequest,
    ContractSubmitRequest,
    ConvertLeadToStudentRequest,
    FollowUp,
    FollowUpCreateRequest,
    Lead,
    LeadContract,
    LeadCreateRequest,
    LeadDetail,
    LeadPage,
    LeadStatus,
    LeadUpdateRequest,
    PendingContract,
    PendingContractList,
    ProfileSummary,
    StudentAccount,
    StudentDraft,
)
from app.modules.notification.service import notify
from app.modules.todo.repository import todo_item
from app.modules.todo.service import create_todo

_CST = timezone(timedelta(hours=8))
_TERMINAL = {"signed", "lost"}
_STATUSES = {"new", "contacting", "qualified", "signed", "lost"}
# 状态只能由业务动作推进：研判完成 → qualified，开始沟通 → contacting，合同审核通过 → signed。
_TRANSITIONS: dict[str, set[str]] = {
    "new": {"qualified"},
    "qualified": {"contacting", "signed"},
    "contacting": {"signed"},
}


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _to_cst(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value.astimezone(_CST)


def _to_db_time(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(_CST).replace(tzinfo=None)


def _normalize_contact(value: str | None) -> str:
    return (value or "").replace(" ", "").replace("-", "")


def _not_found() -> AppError:
    return AppError("LEAD_NOT_FOUND", 404, "线索不存在")


def _scope(user: CurrentUser) -> list:
    lead = repository.crm_lead
    if user.role_code == "admin":
        return []
    if user.role_code == "manager":
        if not user.department:
            return [false()]
        colleagues = select(repository.sys_user.c.id).where(
            repository.sys_user.c.department == user.department,
            repository.sys_user.c.user_type == "employee",
        )
        return [lead.c.owner_employee_id.in_(colleagues)]
    return [lead.c.owner_employee_id == user.id]


def _ensure_assignable(db: Session, user: CurrentUser, target_id: int) -> None:
    if user.role_code not in ("admin", "manager"):
        raise AppError("FORBIDDEN", 403, "普通员工不能更改线索负责人",
                       {"required_role": ["admin", "manager"]})
    target = _active_owner(db, target_id)
    if target["user_type"] != "employee":
        raise AppError("INVALID_REQUEST", 400, "负责人必须是状态正常的员工")
    if user.role_code == "manager" and (not user.department or target["department"] != user.department):
        raise AppError("FORBIDDEN", 403, "只能将线索指派给本部门员工", {"required_role": "manager"})


def _check_transition(current: LeadStatus, target: LeadStatus) -> None:
    allowed: set[str] = set() if current in _TERMINAL else _TRANSITIONS.get(current, set()) | {"lost"}
    if target not in allowed:
        raise AppError("INVALID_STATUS_TRANSITION", 400, f"不允许从 {current} 流转到 {target}",
                       {"from": current, "to": target})


def _lead_data(row) -> dict:
    data = dict(row)
    for key in ("create_time", "last_contact_time"):
        if data.get(key) is not None:
            data[key] = _to_cst(data[key])
    return data


def lead_out(row) -> Lead:
    return Lead.model_validate(_lead_data(row))


def _follow_out(row) -> FollowUp:
    data = dict(row)
    data["create_time"] = _to_cst(data["create_time"])
    return FollowUp.model_validate(data)


def list_leads(
    db: Session,
    user: CurrentUser,
    *,
    status: LeadStatus | None,
    statuses: str | None,
    owner_id: int | None,
    keyword: str | None,
    source_channel: str | None,
    page: int,
    page_size: int,
    sort: str | None = None,
    pool: bool = False,
    has_pending_contract: bool | None = None,
    has_student: bool | None = None,
) -> LeadPage:
    lead = repository.crm_lead
    if pool:
        conditions = [lead.c.owner_employee_id.is_(None), lead.c.status.not_in(_TERMINAL)]
    else:
        conditions = [*_scope(user), lead.c.owner_employee_id.is_not(None)]
    if status is not None:
        conditions.append(lead.c.status == status)
    if statuses:
        requested = {item.strip() for item in statuses.split(",") if item.strip()}
        invalid = requested - _STATUSES
        if invalid:
            raise AppError("INVALID_REQUEST", 400, "无效的线索状态筛选",
                           {"statuses": sorted(invalid)})
        if requested:
            conditions.append(lead.c.status.in_(requested))
    if owner_id is not None:
        conditions.append(lead.c.owner_employee_id == owner_id)
    if source_channel is not None:
        conditions.append(lead.c.source_channel == source_channel)
    if has_pending_contract is not None:
        contract = repository.crm_lead_contract
        pending = select(contract.c.id).where(
            contract.c.lead_id == lead.c.id, contract.c.status == "pending",
        ).exists()
        conditions.append(pending if has_pending_contract else ~pending)
    if has_student is not None:
        conditions.append(lead.c.student_id.is_not(None) if has_student else lead.c.student_id.is_(None))
    if keyword:
        like = f"%{keyword}%"
        conditions.append(lead.c.customer_name.like(like) | lead.c.contact_info.like(like))
    total = repository.count_leads(db, conditions)
    order = sorting.parse_sort(sort, ("create_time", "last_contact_time", "status"))
    rows = repository.list_leads(db, conditions, (page - 1) * page_size, page_size,
                                 sort=order)
    return LeadPage(page=page, page_size=page_size, total=total,
                    items=[lead_out(row) for row in rows])


def claim_candidates(db: Session, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
    text = query.strip()
    if not text:
        return []
    lead = repository.crm_lead
    like = f"%{text}%"
    contact = _normalize_contact(text)
    matches = lead.c.customer_name.like(like) | lead.c.contact_info.like(like)
    if contact:
        matches = matches | lead.c.contact_normalized.like(f"%{contact}%")
    rows = db.execute(select(
        lead.c.id,
        lead.c.customer_name,
        lead.c.contact_info,
        lead.c.source_channel,
        lead.c.create_time,
    ).where(
        lead.c.owner_employee_id.is_(None),
        lead.c.status.not_in(_TERMINAL),
        matches,
    ).order_by(lead.c.create_time.desc(), lead.c.id.desc()).limit(limit)).mappings().all()
    return [dict(row) for row in rows]


def _active_owner(db: Session, owner_id: int):
    owner = repository.lock_owner(db, owner_id)
    if owner is None or owner["status"] != "normal":
        raise AppError("INVALID_REQUEST", 400, "负责人账号不可用")
    return owner


def _assigned(db: Session, lead_id: int, owner_id: int, customer_name: str) -> None:
    title = f"跟进线索：{customer_name}"
    notify(owner_id, "lead_assigned", title, "你已成为该线索的负责人", "lead", lead_id, db=db)
    create_todo(owner_id, "custom", title, related_type="lead", related_id=lead_id, db=db)


def _cancel_tasks(db: Session, lead_ids) -> None:
    db.execute(update(todo_item).where(
        todo_item.c.related_type == "lead", todo_item.c.related_id.in_(lead_ids),
        todo_item.c.status.in_(("pending", "in_progress")),
    ).values(status="cancelled", update_time=_now()))


def release_disabled_owner(db: Session, owner_id: int) -> None:
    lead = repository.crm_lead
    conditions = (lead.c.owner_employee_id == owner_id, lead.c.status.not_in(_TERMINAL))
    ids = db.scalars(select(lead.c.id).where(*conditions).with_for_update()).all()
    if ids:
        _cancel_tasks(db, ids)
        now = _now()
        db.execute(update(lead).where(lead.c.id.in_(ids)).values(
            owner_employee_id=None, pool_since=now, update_time=now))


def release_lead(db: Session, user: CurrentUser, lead_id: int) -> Lead:
    row = repository.get_scoped_lead(db, lead_id, _scope(user), lock=True)
    if row is None:
        raise _not_found()
    if row["owner_employee_id"] is None or row["status"] in _TERMINAL:
        raise AppError("LEAD_UNAVAILABLE", 409, "只有名下未关闭线索可以退回")
    now = _now()
    _cancel_tasks(db, [lead_id])
    repository.update_lead(db, lead_id, dict(owner_employee_id=None, pool_since=now, update_time=now))
    result = lead_out(repository.get_lead(db, lead_id))
    db.commit()
    return result


def _take_from_pool(db: Session, row, owner_id: int, now: datetime) -> None:
    repository.update_lead(db, row["id"], dict(owner_employee_id=owner_id, pool_since=None, update_time=now))
    _assigned(db, row["id"], owner_id, row["customer_name"])


def claim_lead(db: Session, user: CurrentUser, lead_id: int) -> Lead:
    if user.user_type != "employee":
        raise AppError("FORBIDDEN", 403, "仅员工可认领", {"required_role": "employee"})
    if user.role_code == "manager" and not user.department:
        raise AppError("FORBIDDEN", 403, "主管需先设置部门才能跟进线索", {"required_role": "manager"})
    row = repository.get_scoped_lead(db, lead_id, [], lock=True)
    if row is None:
        raise _not_found()
    if row["owner_employee_id"] is not None or row["status"] in _TERMINAL:
        raise AppError("LEAD_UNAVAILABLE", 409, "此线索已不可认领")
    _active_owner(db, user.id)
    _take_from_pool(db, row, user.id, _now())
    result = lead_out(repository.get_lead(db, lead_id))
    db.commit()
    return result


def assign_overdue(db: Session) -> bool:
    """Assign one lead per transaction. Workers serialize on the oldest due row."""
    lead = repository.crm_lead
    now = _now()
    row = db.execute(select(lead).where(
        lead.c.owner_employee_id.is_(None), lead.c.pool_since <= now - timedelta(hours=24),
        lead.c.status.not_in(_TERMINAL),
    ).order_by(lead.c.pool_since, lead.c.id).limit(1).with_for_update()).mappings().first()
    if row is None:
        return False
    owner_id = repository.least_loaded_employee(db, _TERMINAL)
    if owner_id is None:
        return False
    _take_from_pool(db, row, owner_id, now)
    db.commit()
    return True


def create_lead(db: Session, user: CurrentUser, body: LeadCreateRequest, *,
                initial_status: LeadStatus = "new") -> Lead:
    owner_id = user.id
    if body.owner_employee_id is not None and body.owner_employee_id != user.id:
        _ensure_assignable(db, user, body.owner_employee_id)
        owner_id = body.owner_employee_id
    else:
        _active_owner(db, owner_id)
    normalized = _normalize_contact(body.contact_info)
    values = body.model_dump(exclude_unset=True, exclude={"owner_employee_id"})
    now = _now()
    values.update(status=initial_status, owner_employee_id=owner_id, create_time=now, update_time=now)
    try:
        lead_id = repository.insert_lead(db, values)
        _assigned(db, lead_id, owner_id, body.customer_name)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = repository.find_by_normalized_contact(db, normalized) if normalized else None
        if existing is None:
            raise
        raise AppError("DUPLICATE_LEAD", 409, "该联系方式已存在线索",
                       {"existing_lead_id": existing}) from None
    return lead_out(repository.get_lead(db, lead_id))


def _temporary_password() -> str:
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(12))


def convert_to_student(db: Session, user: CurrentUser, lead_id: int,
                       body: ConvertLeadToStudentRequest) -> StudentAccount:
    row = repository.get_scoped_lead(db, lead_id, _scope(user), lock=True)
    if row is None:
        raise _not_found()
    if row["status"] != "signed":
        raise AppError("LEAD_NOT_SIGNED", 409, "只有已签约线索可以开通学生账号")
    if row["student_id"] is not None:
        raise AppError("STUDENT_ALREADY_CREATED", 409, "该线索已开通学生账号",
                       {"student_id": row["student_id"]})

    teacher_id = body.class_teacher_id or row["owner_employee_id"]
    if teacher_id is None:
        raise AppError("INVALID_REQUEST", 400, "请选择班主任")
    teacher = repository.lock_owner(db, teacher_id)
    if teacher is None or teacher["user_type"] != "employee" or teacher["status"] != "normal":
        raise AppError("INVALID_REQUEST", 400, "班主任必须是状态正常的员工")

    normalized = _normalize_contact(row["contact_info"])
    if normalized and repository.find_student_by_contact(db, normalized) is not None:
        raise AppError("STUDENT_ACCOUNT_EXISTS", 409, "该联系方式已有学生账号")
    if repository.username_exists(db, body.username):
        raise AppError("USERNAME_TAKEN", 409, "用户名已存在", {"username": body.username})
    role_id = repository.student_role_id(db)
    if role_id is None:
        raise AppError("INVALID_REQUEST", 400, "学生角色未配置")

    password = body.password.get_secret_value() if body.password is not None else _temporary_password()
    now = _now()
    try:
        user_id = repository.insert_user(db, {
            "username": body.username,
            "password_hash": hash_password(password),
            "must_change_password": 1,
            "real_name": row["customer_name"],
            "user_type": "student",
            "role_id": role_id,
            "department": None,
            "contact_info": row["contact_info"],
            "status": "normal",
            "create_time": now,
        })
        student_no = body.student_no or f"S{now.year}{user_id:04d}"
        student_id = repository.insert_student_info(db, {
            "user_id": user_id,
            "student_no": student_no,
            "school": body.school,
            "major": body.major,
            "grade": body.grade,
            "abroad_country": body.abroad_country,
            "class_teacher_id": teacher_id,
            "enroll_date": body.enroll_date,
            "status": "active",
            "create_time": now,
            "update_time": now,
        })
        repository.update_lead(db, lead_id, {"student_id": student_id, "update_time": now})
        db.commit()
    except IntegrityError:
        db.rollback()
        if repository.username_exists(db, body.username):
            raise AppError("USERNAME_TAKEN", 409, "用户名已存在",
                           {"username": body.username}) from None
        raise AppError("STUDENT_ACCOUNT_EXISTS", 409, "该联系方式已有学生账号") from None
    return StudentAccount(student_id=student_id, user_id=user_id, username=body.username,
                          temporary_password=password, student_no=student_no)


def get_lead(db: Session, user: CurrentUser, lead_id: int) -> LeadDetail:
    row = repository.get_scoped_lead(db, lead_id, _scope(user))
    if row is None:
        raise _not_found()
    profile_summary = None
    if row["customer_profile_id"] is not None:
        profile = repository.get_profile(db, int(row["customer_profile_id"]))
        if profile is not None:
            profile_summary = ProfileSummary.model_validate(dict(profile))
    follow_ups = [_follow_out(item) for item in repository.list_follow_ups(db, lead_id, 20)]
    return LeadDetail(**_lead_data(row), follow_ups=follow_ups, profile_summary=profile_summary)


def update_lead(db: Session, user: CurrentUser, lead_id: int, body: LeadUpdateRequest) -> Lead:
    row = repository.get_scoped_lead(db, lead_id, _scope(user), lock=True)
    if row is None:
        raise _not_found()

    values = body.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise AppError("INVALID_REQUEST", 400, "更新字段不能为 null")
    if row["status"] in _TERMINAL and any(row[key] != value for key, value in values.items()):
        raise AppError("INVALID_STATUS_TRANSITION", 400, "终态线索不可修改",
                       {"from": row["status"], "to": values.get("status", row["status"])})
    target_status = values.get("status")
    if target_status is not None and target_status != row["status"]:
        if target_status != "lost":
            raise AppError("STATUS_MANAGED_BY_WORKFLOW", 409,
                           "线索状态由研判、跟进或合同审核推进，不能直接修改",
                           {"from": row["status"], "to": target_status})
        if not (values.get("lost_reason") or "").strip():
            raise AppError("INVALID_REQUEST", 400, "标记流失时必须填写流失原因")

    target_owner = values.get("owner_employee_id")
    if target_owner is not None and target_owner != row["owner_employee_id"]:
        _ensure_assignable(db, user, target_owner)
        values["pool_since"] = None
        _cancel_tasks(db, [lead_id])
        _assigned(db, lead_id, target_owner, row["customer_name"])

    if values.get("last_contact_time") is not None:
        values["last_contact_time"] = _to_db_time(values["last_contact_time"])
    if not values:
        return lead_out(row)

    values["update_time"] = _now()
    repository.update_lead(db, lead_id, values)
    db.commit()
    return lead_out(repository.get_lead(db, lead_id))


def add_follow_up(db: Session, user: CurrentUser, lead_id: int,
                  body: FollowUpCreateRequest) -> FollowUp:
    row = repository.get_scoped_lead(db, lead_id, _scope(user), lock=True)
    if row is None:
        if repository.get_lead(db, lead_id) is None:
            raise _not_found()
        raise AppError("FORBIDDEN", 403, "无权跟进该线索", {"required_role": "owner_or_manager"})

    content = body.content.strip()
    if not content:
        raise AppError("INVALID_REQUEST", 400, "跟进内容不能为空")

    now = _now()
    follow_up_id = repository.insert_follow_up(db, {
        "lead_id": lead_id, "employee_id": user.id, "follow_type": body.follow_type,
        "content": content, "next_plan": body.next_plan, "create_time": now,
    })
    # 跟进只记录接触，任何阶段都不改变线索状态；进入沟通由 start_communication 显式触发。
    repository.update_lead(db, lead_id, {"last_contact_time": now, "update_time": now})
    db.commit()
    return _follow_out(repository.get_follow_up(db, follow_up_id))


def start_communication(db: Session, user: CurrentUser, lead_id: int) -> Lead:
    row = _scoped_or_error(db, user, lead_id, lock=True)
    _check_transition(row["status"], "contacting")
    now = _now()
    repository.update_lead(db, lead_id, {"status": "contacting", "update_time": now})
    db.commit()
    return lead_out(repository.get_lead(db, lead_id))


def upsert_lead(db: Session, actor: CurrentUser | None, body: AiLeadUpsertRequest) -> Lead:
    if actor is not None and actor.role_code == "student":
        raise AppError("FORBIDDEN", 403, "此操作需要员工身份", {"required_role": "employee"})
    fields = {key: value.strip() for key, value in body.model_dump(exclude={"owner_employee_id"}).items()
              if isinstance(value, str) and value.strip()}
    normalized = _normalize_contact(fields.get("contact_info"))
    if not fields.get("customer_name") or not normalized:
        raise AppError("INVALID_REQUEST", 400, "姓名和联系方式不能为空")

    existing = repository.find_by_normalized_contact(db, normalized)
    if existing is None:
        owner_id = body.owner_employee_id
        if actor is None:
            owner_id = None
        else:
            owner_id = actor.id if owner_id is None else owner_id
            if owner_id != actor.id:
                _ensure_assignable(db, actor, owner_id)
            else:
                _active_owner(db, owner_id)
        now = _now()
        values = {"source_channel": "chat", **fields, "owner_employee_id": owner_id,
                  "status": "new", "create_time": now, "update_time": now,
                  "pool_since": now if owner_id is None else None}
        try:
            lead_id = repository.insert_lead(db, values)
            if owner_id is not None:
                _assigned(db, lead_id, owner_id, fields["customer_name"])
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = repository.find_by_normalized_contact(db, normalized)
            if existing is None:
                raise
        else:
            return lead_out(repository.get_lead(db, lead_id))

    scope = _scope(actor) if actor is not None else []
    row = repository.get_scoped_lead(db, existing, scope, lock=True)
    if row is None:
        raise _not_found()
    if body.owner_employee_id is not None and body.owner_employee_id != row["owner_employee_id"]:
        raise AppError("FORBIDDEN", 403, "移交线索请使用负责人变更操作",
                       {"required_role": ["admin", "manager"]})
    if row["status"] in _TERMINAL and any(row[key] != value for key, value in fields.items()):
        raise AppError("INVALID_STATUS_TRANSITION", 400, "终态线索不可修改")
    repository.update_lead(db, existing, {**fields, "update_time": _now()})
    db.commit()
    return lead_out(repository.get_lead(db, existing))


def _scoped_or_error(db: Session, user: CurrentUser, lead_id: int, *, lock: bool = False):
    row = repository.get_scoped_lead(db, lead_id, _scope(user), lock=lock)
    if row is not None:
        return row
    if repository.get_lead(db, lead_id) is None:
        raise _not_found()
    raise AppError("FORBIDDEN", 403, "无权操作该线索", {"required_role": "owner_or_manager"})


def profiling_target(db: Session, user: CurrentUser, lead_id: int) -> dict:
    """研判入口的权限与状态前置校验；不改库。"""
    row = _scoped_or_error(db, user, lead_id)
    if row["status"] in _TERMINAL:
        raise AppError("LEAD_CLOSED", 409, "已签约或已流失线索不能再发起研判",
                       {"status": row["status"]})
    return row


def profile_id_for_lead(db: Session, user: CurrentUser, lead_id: int) -> int | None:
    """按线索可见范围取关联研判编号，用于线索详情查看研判。"""
    row = repository.get_scoped_lead(db, lead_id, _scope(user))
    if row is None:
        raise _not_found()
    return row["customer_profile_id"]


def attach_profile(db: Session, user: CurrentUser, lead_id: int, profile_id: int,
                   fields: dict) -> None:
    """把研判结果回写到同一条线索；只有 new 会推进到 qualified。"""
    row = _scoped_or_error(db, user, lead_id, lock=True)
    values = {"customer_profile_id": profile_id, "update_time": _now()}
    for key in ("gender", "age", "education_level", "intended_country", "intended_major"):
        value = fields.get(key)
        if value not in (None, ""):
            values[key] = value
    if row["status"] == "new":
        _check_transition("new", "qualified")
        values["status"] = "qualified"
    repository.update_lead(db, lead_id, values)
    db.commit()


def _json_load(value, fallback):
    try:
        parsed = json.loads(value) if value else fallback
    except (TypeError, ValueError):
        return fallback
    return parsed if isinstance(parsed, type(fallback)) else fallback


def _contract_out(row) -> LeadContract:
    data = dict(row)
    data["attachment_ids"] = _json_load(data.get("attachment_ids"), [])
    data["ai_issues"] = _json_load(data.get("ai_issues"), [])
    data["ai_key_facts"] = _json_load(data.get("ai_key_facts"), {})
    for key in ("submit_time", "review_time"):
        if data.get(key) is not None:
            data[key] = _to_cst(data[key])
    return LeadContract.model_validate(data)


def _reviewer_id(db: Session, row) -> int | None:
    owner = repository.lock_owner(db, row["owner_employee_id"]) if row["owner_employee_id"] else None
    users, roles = repository.sys_user, repository.sys_role
    manager_role = select(roles.c.id).where(roles.c.role_code == "manager").scalar_subquery()
    if owner is not None and owner["department"]:
        reviewer = db.scalar(select(users.c.id).where(
            users.c.role_id == manager_role, users.c.status == "normal",
            users.c.department == owner["department"],
        ).order_by(users.c.id).limit(1))
        if reviewer is not None:
            return reviewer
    admin_role = select(roles.c.id).where(roles.c.role_code == "admin").scalar_subquery()
    return db.scalar(select(users.c.id).where(
        users.c.role_id == admin_role, users.c.status == "normal",
    ).order_by(users.c.id).limit(1))


def submit_contract(db: Session, user: CurrentUser, lead_id: int,
                    body: ContractSubmitRequest) -> LeadContract:
    row = _scoped_or_error(db, user, lead_id, lock=True)
    if row["owner_employee_id"] != user.id:
        raise AppError("FORBIDDEN", 403, "只有线索负责人可以提交签约材料")
    if row["status"] not in ("qualified", "contacting"):
        raise AppError("LEAD_NOT_READY", 409, "只有已研判或沟通中的线索可以提交签约材料",
                       {"status": row["status"]})
    file_row, path = accessible_file(db, user, body.file_id)
    for attachment_id in body.attachment_ids:
        accessible_file(db, user, attachment_id)

    now = _now()
    contract_id = repository.insert_contract(db, {
        "lead_id": lead_id,
        "file_id": body.file_id,
        "file_name": file_row["original_name"],
        "attachment_ids": json.dumps(body.attachment_ids, ensure_ascii=False),
        "note": body.note,
        "submitter_id": user.id,
        "submit_time": now,
        "ai_state": "unavailable",
        "status": "pending",
        "create_time": now,
        "update_time": now,
    })
    db.commit()

    try:
        result = ai.review_contract(path, user.id)
    except (ai.AiUnavailable, ai.AiInvalid) as exc:
        state = exc.state
        issues = ["AI 未能完成合同审核，请人工复核"]
        result = {"state": state, "pass": False, "issues": issues, "key_facts": {}, "raw": None}

    values = {
        "ai_state": result["state"],
        "ai_issues": json.dumps(result["issues"], ensure_ascii=False),
        "ai_key_facts": json.dumps(result["key_facts"], ensure_ascii=False),
        "ai_raw": result.get("raw"),
        "update_time": _now(),
    }
    if result["pass"]:
        _check_transition(row["status"], "signed")
        values["status"] = "auto_approved"
        repository.update_contract(db, contract_id, values)
        repository.update_lead(db, lead_id, {"status": "signed", "update_time": _now()})
    else:
        repository.update_contract(db, contract_id, values)
        reviewer_id = _reviewer_id(db, row)
        if reviewer_id is not None:
            details = "；".join(result["issues"]) or "AI 未给出具体问题"
            create_todo(
                reviewer_id, "custom", f"合同待复核：{row['customer_name']}",
                (f"AI 结论：{'存疑' if result['state'] != 'failed' else '不通过'}。{details}")[:500],
                related_type="lead", related_id=lead_id, priority="high", db=db,
            )
    db.commit()
    return _contract_out(repository.get_contract(db, lead_id, contract_id))


def list_contracts(db: Session, user: CurrentUser, lead_id: int) -> ContractList:
    _scoped_or_error(db, user, lead_id)
    items = [_contract_out(row) for row in repository.list_contracts(db, lead_id)]
    return ContractList(items=items)


def list_pending_contracts(db: Session, user: CurrentUser) -> PendingContractList:
    """签约管理页的待复核队列；所有员工共用，复核用于限制 AI 判定而非限制人。"""
    rows = repository.list_pending_contracts(db)
    items = [
        PendingContract(**_contract_out(row).model_dump(), customer_name=row["customer_name"] or "")
        for row in rows
    ]
    return PendingContractList(items=items)


def review_contract(db: Session, user: CurrentUser, lead_id: int, contract_id: int,
                    body: ContractReviewRequest) -> LeadContract:
    """任何员工都可以复核；复核只用于确认 AI 结论，不受线索可见范围限制。"""
    row = repository.get_lead(db, lead_id, lock=True)
    if row is None:
        raise _not_found()
    item = repository.get_contract(db, lead_id, contract_id, lock=True)
    if item is None:
        raise AppError("NOT_FOUND", 404, "签约材料不存在")
    if item["status"] != "pending":
        raise AppError("CONTRACT_NOT_PENDING", 409, "该签约材料已复核")

    now = _now()
    values = {"reviewer_id": user.id, "review_time": now, "update_time": now,
              "review_comment": body.comment}
    if body.decision == "reject":
        if not (body.comment or "").strip():
            raise AppError("INVALID_REQUEST", 400, "退回时必须填写复核意见")
        values["status"] = "rejected"
        repository.update_contract(db, contract_id, values)
    else:
        _check_transition(row["status"], "signed")
        values["status"] = "approved"
        repository.update_contract(db, contract_id, values)
        repository.update_lead(db, lead_id, {"status": "signed", "update_time": now})
    db.commit()
    return _contract_out(repository.get_contract(db, lead_id, contract_id))


def student_draft(db: Session, user: CurrentUser, lead_id: int) -> StudentDraft:
    row = _scoped_or_error(db, user, lead_id)
    if row["status"] != "signed":
        raise AppError("LEAD_NOT_SIGNED", 409, "只有已签约线索可以起草学籍")
    profile = (repository.get_profile_full(db, int(row["customer_profile_id"]))
               if row["customer_profile_id"] is not None else None)
    follow_ups = [
        {"follow_type": f["follow_type"], "content": f["content"], "next_plan": f["next_plan"],
         "create_time": f["create_time"]}
        for f in reversed(repository.list_follow_ups(db, lead_id, 10))
    ]
    teachers = [dict(item) for item in repository.active_employees(db)]
    lead = {key: row[key] for key in (
        "customer_name", "contact_info", "gender", "age", "education_level",
        "intended_country", "intended_major", "background_info", "remark",
    ) if row[key] not in (None, "")}
    if profile is not None:
        lead["profile"] = {
            "match_result": profile["match_result"],
            "matched_product": profile["matched_product"],
            "match_reason": profile["match_reason"],
            "recommended_programs": _json_load(profile["recommended_programs"], []),
            "background_info": _json_load(profile["background_info"], {}),
        }
    try:
        draft = ai.draft_student(user.id, lead, follow_ups, teachers)
    except (ai.AiUnavailable, ai.AiInvalid) as exc:
        raise AppError("AI_UNAVAILABLE", 503, "AI 起草服务暂不可用，请手动填写") from exc
    return StudentDraft.model_validate(draft)
