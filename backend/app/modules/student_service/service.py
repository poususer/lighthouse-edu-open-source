from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core import audit, sorting
from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.feedback import repository as feedback_repository
from app.modules.lead.repository import lock_owner
from app.modules.notification import service as notification_service
from app.modules.file import service as file_service
from app.modules.psych import repository as psych_repository
from app.modules.student_service import repository, scopes
from app.modules.todo import service as todo_service
from app.modules.student_service.schemas import (
    LeaveCreateRequest,
    LeaveDecisionRequest,
    LeaveRequest,
    LeaveRequestPage,
    LeaveStatus,
    StudentInfo,
    StudentProfile,
    StudentProfileUpdateRequest,
    StudentTransferRequest,
    StudentTransferResult,
    StudentRosterItem,
    StudentRosterPage,
)

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_LEAVE_LABELS = {"sick": "病假", "personal": "事假", "emergency": "紧急请假"}
_DECISION_LABELS = {"approved": "通过", "rejected": "被驳回"}


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _to_cst(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value.astimezone(_CST)


def _to_db_time(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(_CST).replace(tzinfo=None)


def require_student(db: Session, user: CurrentUser):
    if user.role_code != "student":
        raise AppError("NOT_A_STUDENT", 403, "当前账号不是学生")
    student = repository.student_by_user(db, user.id)
    if student is None:
        raise AppError("NOT_A_STUDENT", 403, "未找到当前用户的学生档案")
    return student


def get_my_info(db: Session, user: CurrentUser) -> StudentInfo:
    student = require_student(db, user)
    return StudentInfo.model_validate(dict(student))


def _ensure_profile_scope(db: Session, user: CurrentUser, student) -> None:
    """读取学籍：管理员全部、主管本部门、班主任自己学生、员工自己负责、学生本人。"""
    if user.role_code == "student" and student["user_id"] == user.id:
        return
    if student["class_teacher_id"] == user.id:
        return
    scopes.ensure_student_scope(db, user, student["id"])


def _ensure_profile_writer(user: CurrentUser, student) -> None:
    """修改学籍只允许管理员或该学生的班主任（员工/班主任角色）。

    主管、仅作为负责顾问的普通员工、学生都不能改。
    """
    if user.role_code == "admin":
        return
    if user.role_code in {"team_leader", "employee"} and student["class_teacher_id"] == user.id:
        return
    raise scopes.forbidden("仅管理员或该学生的班主任可以修改学籍")


def get_student_profile(db: Session, user: CurrentUser, student_id: int) -> StudentProfile:
    student = repository.student_profile(db, student_id)
    if student is None:
        raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
    _ensure_profile_scope(db, user, student)
    audit.record_read("student_info", student_id)
    return StudentProfile.model_validate(dict(student))


def list_students(
    db: Session, user: CurrentUser, *, page: int, page_size: int,
) -> StudentRosterPage:
    if user.role_code == "student":
        raise scopes.forbidden("该操作仅限员工")
    conditions = []
    scope = scopes.student_ids_for(user)
    if scope is not None:
        conditions.append(repository.student_info.c.id.in_(scope))
    total = repository.count_students(db, conditions)
    rows = repository.list_students(db, conditions, (page - 1) * page_size, page_size)
    return StudentRosterPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[StudentRosterItem.model_validate(dict(row)) for row in rows],
    )


def update_student_profile(db: Session, user: CurrentUser, student_id: int,
                           body: StudentProfileUpdateRequest) -> StudentProfile:
    student = repository.student_profile(db, student_id)
    if student is None:
        raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
    _ensure_profile_scope(db, user, student)
    _ensure_profile_writer(user, student)

    values = body.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise AppError("INVALID_REQUEST", 400, "更新字段不能为 null")
    if not values:
        return StudentProfile.model_validate(dict(student))
    values["update_time"] = _now()
    repository.update_student(db, student_id, values)
    db.commit()
    return get_student_profile(db, user, student_id)


def _ensure_transfer_permission(user: CurrentUser, student) -> None:
    if user.role_code == "admin":
        return
    if user.role_code != "manager" and student["class_teacher_id"] == user.id:
        return
    raise scopes.forbidden("只有管理员或当前班主任可以转交学生")


def _notify_transfer(
    db: Session, student, old_teacher_id: int | None, new_teacher_id: int,
    counts: tuple[int, int, int], reason: str | None,
) -> None:
    student_name = repository.user_name(db, student["user_id"]) or "学生"
    previous = repository.user_name(db, old_teacher_id) if old_teacher_id else "无"
    leave_count, ticket_count, alert_count = counts
    content = (
        f"学生「{student_name}」已转由你负责（原班主任：{previous}）。"
        f"转入未决事项：请假 {leave_count} 条、工单 {ticket_count} 条、心理预警 {alert_count} 条。"
    )
    if reason and reason.strip():
        content += f"转交说明：{reason.strip()}"
    notification_service.notify(
        new_teacher_id, notification_service.STUDENT_TRANSFERRED, "学生转接", content,
        "student", student["id"], db=db,
    )


def transfer_student(
    db: Session, user: CurrentUser, student_id: int, body: StudentTransferRequest,
) -> StudentTransferResult:
    student = repository.lock_student(db, student_id)
    if student is None:
        raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
    _ensure_transfer_permission(user, student)

    new_teacher_id = body.class_teacher_id
    old_teacher_id = student["class_teacher_id"]
    if new_teacher_id == user.id:
        raise AppError("INVALID_REQUEST", 400, "不能把学生转交给自己")
    if new_teacher_id == old_teacher_id:
        raise AppError("INVALID_REQUEST", 400, "该学生已由该班主任负责")
    teacher = lock_owner(db, new_teacher_id)
    if teacher is None or teacher["user_type"] != "employee" or teacher["status"] != "normal":
        raise AppError("INVALID_REQUEST", 400, "新班主任必须是状态正常的员工")

    now = _now()
    leaves = repository.pending_leaves_for_transfer(db, student_id)
    tickets = (feedback_repository.open_tickets_for_transfer(db, student_id, old_teacher_id)
               if old_teacher_id is not None else [])
    alerts = (psych_repository.open_alerts_for_transfer(db, student_id, old_teacher_id)
              if old_teacher_id is not None else [])

    repository.update_student(db, student_id, {
        "class_teacher_id": new_teacher_id,
        "update_time": now,
    })
    for leave in leaves:
        repository.update_leave(db, leave["id"], {
            "approver_id": new_teacher_id,
            "update_time": now,
        })
        todo_service.reassign_related(db, "leave_request", leave["id"], new_teacher_id)
    for ticket in tickets:
        feedback_repository.update_ticket(db, ticket["id"], {
            "assignee_id": new_teacher_id,
            "update_time": now,
        })
        todo_service.reassign_related(db, "feedback_ticket", ticket["id"], new_teacher_id)
    for alert in alerts:
        psych_repository.update_alert(db, alert["id"], {
            "teacher_id": new_teacher_id,
            "update_time": now,
        })
        todo_service.reassign_related(db, "psych_alert", alert["id"], new_teacher_id)

    counts = (len(leaves), len(tickets), len(alerts))
    _notify_transfer(db, student, old_teacher_id, new_teacher_id, counts, body.reason)
    db.commit()
    return StudentTransferResult(
        student_id=student_id,
        class_teacher_id=new_teacher_id,
        previous_class_teacher_id=old_teacher_id,
        leave_count=counts[0],
        ticket_count=counts[1],
        alert_count=counts[2],
    )


def _leave_out(row) -> LeaveRequest:
    data = dict(row)
    for key in ("start_time", "end_time", "approval_time", "create_time"):
        data[key] = _to_cst(data.get(key))
    return LeaveRequest.model_validate(data)


def create_leave(db: Session, user: CurrentUser, body: LeaveCreateRequest) -> LeaveRequest:
    student = require_student(db, user)
    reason = (body.reason or "").strip()
    if not reason:
        raise AppError("INVALID_REQUEST", 400, "请假事由不能为空")
    start = _to_db_time(body.start_time)
    end = _to_db_time(body.end_time)
    if start >= end:
        raise AppError("INVALID_REQUEST", 400, "请假开始时间必须早于结束时间")

    now = _now()
    attachment_url = None
    if body.attachment_file_id is not None:
        attachment, _ = file_service.accessible(db, user, body.attachment_file_id)
        attachment_url = f"/api/v1/files/{attachment['file_key']}"
    leave_id = repository.insert_leave(db, {
        "attachment_url": attachment_url,
        "student_id": student["id"],
        "service_type": "leave",
        "leave_type": body.leave_type,
        "start_time": start,
        "end_time": end,
        "reason": reason,
        "status": "pending",
        "approver_id": student["class_teacher_id"],
        "create_time": now,
        "update_time": now,
    })
    if student["class_teacher_id"] is not None:
        todo_service.create_todo(
            student["class_teacher_id"], "leave_approval", f"请假审批：{_LEAVE_LABELS[body.leave_type]}",
            description=reason, related_type="leave_request", related_id=leave_id, db=db,
        )
    db.commit()
    return _leave_out(repository.get_leave(db, leave_id))


def list_leaves(
    db: Session,
    user: CurrentUser,
    *,
    status: LeaveStatus | None,
    student_id: int | None,
    page: int,
    page_size: int,
    sort: str | None = None,
) -> LeaveRequestPage:
    conditions = [repository.student_admin_service.c.service_type == "leave"]
    if user.role_code == "student":
        student = require_student(db, user)
        if student_id is not None and student_id != student["id"]:
            raise scopes.forbidden()
        conditions.append(repository.student_admin_service.c.student_id == student["id"])
    elif student_id is not None:
        scopes.ensure_student_scope(db, user, student_id)
        conditions.append(repository.student_admin_service.c.student_id == student_id)
    else:
        scope = scopes.student_ids_for(user)
        if scope is not None:
            conditions.append(repository.student_admin_service.c.student_id.in_(scope))
    if status is not None:
        conditions.append(repository.student_admin_service.c.status == status)

    total = repository.count_leaves(db, conditions)
    order = sorting.parse_sort(sort, ("create_time", "start_time"))
    rows = repository.list_leaves(db, conditions, (page - 1) * page_size, page_size,
                                  sort=order)
    return LeaveRequestPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[_leave_out(row) for row in rows],
    )


def decide_leave(
    db: Session, user: CurrentUser, request_id: int, body: LeaveDecisionRequest,
) -> LeaveRequest:
    row = repository.get_leave(db, request_id, lock=True)
    if row is None:
        raise AppError("NOT_FOUND", 404, "请假申请不存在")
    if row["approver_id"] != user.id and user.role_code != "admin":
        raise scopes.forbidden("该操作仅限审批人或管理员")

    if row["status"] != "pending":
        raise AppError("ALREADY_DECIDED", 409, "该请假申请已处理")

    comment = (body.comment or "").strip()
    if not comment:
        raise AppError("INVALID_REQUEST", 400, "审批意见不能为空")

    now = _now()
    repository.update_leave(db, request_id, {
        "status": body.decision,
        "approval_comment": comment,
        "approval_time": now,
        "update_time": now,
    })
    student = repository.student_by_id(db, row["student_id"])
    if student is not None:
        label = _LEAVE_LABELS.get(row["leave_type"], row["leave_type"])
        notification_service.notify(
            student["user_id"],
            notification_service.LEAVE_DECIDED,
            "请假审批结果",
            f"你的{label}申请已{_DECISION_LABELS[body.decision]}。审批意见：{comment}",
            "leave_request",
            request_id, db=db,
        )
    todo_service.complete_related(db, "leave_request", request_id)
    db.commit()
    return _leave_out(repository.get_leave(db, request_id))
