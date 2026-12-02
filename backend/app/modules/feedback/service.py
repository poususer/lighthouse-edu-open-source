from datetime import datetime, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core import audit, sorting
from app.core.errors import AppError
from app.modules.auth import repository as auth_repository
from app.modules.auth.schemas import CurrentUser
from app.modules.feedback import repository
from app.modules.feedback.schemas import (
    FeedbackCreateRequest,
    FeedbackResolveRequest,
    FeedbackTicket,
    FeedbackTicketPage,
    FeedbackUpdateRequest,
    SatisfactionRequest,
    TicketStatus,
)
from app.modules.notification import service as notification_service
from app.modules.student_service import repository as student_repository
from app.modules.student_service import scopes
from app.modules.todo import service as todo_service

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_TICKET_LABELS = {"complaint": "投诉", "suggestion": "建议", "consult": "咨询"}


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _to_cst(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value.astimezone(_CST)


def _ticket_out(row) -> FeedbackTicket:
    data = dict(row)
    data["create_time"] = _to_cst(data["create_time"])
    return FeedbackTicket.model_validate(data)


def _require_student(db: Session, user: CurrentUser):
    if user.role_code != "student":
        raise AppError("NOT_A_STUDENT", 403, "当前账号不是学生")
    student = student_repository.student_by_user(db, user.id)
    if student is None:
        raise AppError("NOT_A_STUDENT", 403, "未找到当前用户的学生档案")
    return student


def _require_staff(user: CurrentUser) -> None:
    if user.role_code == "student":
        raise scopes.forbidden("该操作仅限员工")


def _is_class_teacher(db: Session, user_id: int, student_id: int) -> bool:
    student = student_repository.student_by_id(db, student_id)
    return student is not None and student["class_teacher_id"] == user_id


def _can_view(db: Session, user: CurrentUser, row) -> bool:
    if user.role_code == "admin":
        return True
    if user.role_code == "manager":
        scopes.ensure_student_scope(db, user, row["student_id"])
        return True
    if user.role_code == "student":
        student = _require_student(db, user)
        return row["student_id"] == student["id"]
    return row["assignee_id"] == user.id or _is_class_teacher(
        db, user.id, row["student_id"]
    )


def _visibility_conditions(db: Session, user: CurrentUser) -> list:
    ticket = repository.student_feedback_ticket
    if user.role_code == "admin":
        return []
    if user.role_code == "manager":
        return [ticket.c.student_id.in_(scopes.student_ids_for(user))]
    if user.role_code == "team_leader":
        return [ticket.c.student_id.in_(scopes.student_ids_for(user))]
    if user.role_code == "student":
        student = _require_student(db, user)
        return [ticket.c.student_id == student["id"]]
    return [
        or_(
            ticket.c.assignee_id == user.id,
            ticket.c.student_id.in_(student_repository.class_student_ids(user.id)),
        )
    ]


def create_ticket(
    db: Session, user: CurrentUser, body: FeedbackCreateRequest,
) -> FeedbackTicket:
    student = _require_student(db, user)
    title = (body.title or "").strip()
    if not title:
        raise AppError("INVALID_REQUEST", 400, "工单标题不能为空")
    content = (body.content or "").strip()
    if not content:
        raise AppError("INVALID_REQUEST", 400, "工单内容不能为空")

    now = _now()
    teacher_id = student["class_teacher_id"]
    ticket_id = repository.insert_ticket(db, {
        "student_id": student["id"],
        "ticket_type": body.ticket_type,
        "category": body.category,
        "title": title,
        "content": content,
        "detail": body.detail,
        "status": "pending",
        "priority": "medium",
        "assignee_id": teacher_id,
        "is_notified": 0,
        "create_time": now,
        "update_time": now,
    })
    label = _TICKET_LABELS[body.ticket_type]
    subject = f"{label}「{title}」（分类：{body.category or '未分类'}）"
    if teacher_id is not None:
        todo_service.create_todo(
            teacher_id, "complaint_follow", f"{label}处理：{title}"[:255],
            description=content, related_type="feedback_ticket", related_id=ticket_id,
            db=db,
        )
        notification_service.notify(
            teacher_id, notification_service.TICKET_ASSIGNED, "收到新的学生反馈",
            f"学生 {user.real_name} 提交了{subject}，已分派给你，请及时跟进。",
            "feedback_ticket", ticket_id, db=db,
        )
    else:
        for admin_id in repository.normal_admin_ids(db):
            notification_service.notify(
                admin_id, notification_service.TICKET_UNASSIGNED, "有待分配的反馈工单",
                f"学生 {user.real_name} 提交了{subject}，该学生暂无班主任，请指派处理人。",
                "feedback_ticket", ticket_id, db=db,
            )
    db.commit()
    return _ticket_out(repository.get_ticket(db, ticket_id))


def list_tickets(
    db: Session,
    user: CurrentUser,
    *,
    status: TicketStatus | None,
    category: str | None,
    assignee_id: int | None,
    student_id: int | None,
    page: int,
    page_size: int,
    sort: str | None = None,
) -> FeedbackTicketPage:
    audit.record_read("feedback_ticket_list")
    conditions = _visibility_conditions(db, user)
    if student_id is not None:
        conditions.append(repository.student_feedback_ticket.c.student_id == student_id)
    if status is not None:
        conditions.append(repository.student_feedback_ticket.c.status == status)
    if category is not None:
        conditions.append(repository.student_feedback_ticket.c.category == category)
    if assignee_id is not None:
        conditions.append(repository.student_feedback_ticket.c.assignee_id == assignee_id)

    total = repository.count_tickets(db, conditions)
    order = sorting.parse_sort(sort, ("create_time", "priority"))
    rows = repository.list_tickets(db, conditions, (page - 1) * page_size, page_size,
                                   sort=order)
    return FeedbackTicketPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[_ticket_out(row) for row in rows],
    )


def get_ticket(db: Session, user: CurrentUser, ticket_id: int) -> FeedbackTicket:
    audit.record_read("feedback_ticket", ticket_id)
    row = repository.get_ticket(db, ticket_id)
    if row is None:
        raise AppError("NOT_FOUND", 404, "工单不存在")
    if not _can_view(db, user, row):
        raise scopes.forbidden("无权访问该工单")
    return _ticket_out(row)


def update_ticket(
    db: Session, user: CurrentUser, ticket_id: int, body: FeedbackUpdateRequest,
) -> FeedbackTicket:
    _require_staff(user)
    row = repository.get_ticket(db, ticket_id, lock=True)
    if row is None:
        raise AppError("NOT_FOUND", 404, "工单不存在")
    if not _can_view(db, user, row):
        raise scopes.forbidden("无权访问该工单")

    values: dict = {}
    reassigned_to: int | None = None
    if body.assignee_id is not None:
        target = auth_repository.by_id(db, body.assignee_id)
        if target is None or target["status"] != "normal" or target["user_type"] == "student":
            raise AppError("INVALID_REQUEST", 400, "处理人必须是状态正常的员工")
        if (
            user.role_code not in ("admin", "manager")
            and body.assignee_id != user.id
            and row["assignee_id"] != user.id
        ):
            raise scopes.forbidden("只有当前处理人可以转派工单")
        values["assignee_id"] = body.assignee_id
        if body.assignee_id != row["assignee_id"]:
            reassigned_to = body.assignee_id
    if body.priority is not None:
        values["priority"] = body.priority
    if body.status is not None:
        if body.status == "resolved":
            raise AppError("INVALID_REQUEST", 400, "请使用解决接口关闭工单")
        if body.status == "closed":
            if user.role_code != "admin":
                raise scopes.forbidden("只有管理员可以关闭工单")
            if row["status"] != "resolved":
                raise AppError("INVALID_STATUS_TRANSITION", 400, "只有已解决的工单可以关闭")
        if body.status == "processing":
            if row["status"] not in ("pending", "processing"):
                raise AppError(
                    "INVALID_STATUS_TRANSITION", 400,
                    f"不允许从 {row['status']} 流转到 processing",
                )
            effective_assignee = values.get("assignee_id", row["assignee_id"])
            if user.role_code not in ("admin", "manager") and effective_assignee != user.id:
                raise scopes.forbidden("请先认领工单")
        values["status"] = body.status

    if not values:
        return _ticket_out(row)
    values["update_time"] = _now()
    repository.update_ticket(db, ticket_id, values)
    if reassigned_to is not None:
        label = _TICKET_LABELS.get(row["ticket_type"], "反馈")
        ticket_title = row["title"] or "学生反馈"
        if row["status"] in ("pending", "processing"):
            todo_service.complete_related(db, "feedback_ticket", ticket_id)
            todo_service.create_todo(
                reassigned_to, "complaint_follow", f"{label}处理：{ticket_title}"[:255],
                description=row["content"], related_type="feedback_ticket",
                related_id=ticket_id, db=db,
            )
        notification_service.notify(
            reassigned_to, notification_service.TICKET_ASSIGNED, "工单已转派给你",
            f"{label}「{ticket_title}」已转派给你，请及时处理。",
            "feedback_ticket", ticket_id, db=db,
        )
    db.commit()
    return _ticket_out(repository.get_ticket(db, ticket_id))


def resolve_ticket(
    db: Session, user: CurrentUser, ticket_id: int, body: FeedbackResolveRequest,
) -> FeedbackTicket:
    _require_staff(user)
    row = repository.get_ticket(db, ticket_id, lock=True)
    if row is None:
        raise AppError("NOT_FOUND", 404, "工单不存在")
    if user.role_code == "manager":
        scopes.ensure_student_scope(db, user, row["student_id"])
    if user.role_code not in ("admin", "manager") and row["assignee_id"] != user.id:
        raise scopes.forbidden("该操作仅限处理人、经理或管理员")

    if row["status"] in ("resolved", "closed"):
        raise AppError("ALREADY_RESOLVED", 409, "工单已解决")
    solution = body.solution.strip()
    if not solution:
        raise AppError("INVALID_REQUEST", 400, "解决方案不能为空")
    now = _now()
    repository.update_ticket(db, ticket_id, {
        "status": "resolved",
        "solution": solution,
        "update_time": now,
    })
    if body.notify:
        student = student_repository.student_by_id(db, row["student_id"])
        if student is not None:
            title = row["title"] or "反馈工单"
            notification_service.notify(
                student["user_id"],
                notification_service.TICKET_RESOLVED,
                "工单已解决",
                f"你的工单「{title}」已解决：{solution}",
                "feedback_ticket",
                ticket_id, db=db,
            )
            repository.update_ticket(db, ticket_id, {"is_notified": 1})

    todo_service.complete_related(db, "feedback_ticket", ticket_id)
    db.commit()
    return _ticket_out(repository.get_ticket(db, ticket_id))


def rate_ticket(
    db: Session, user: CurrentUser, ticket_id: int, body: SatisfactionRequest,
) -> FeedbackTicket:
    student = _require_student(db, user)
    row = repository.get_ticket(db, ticket_id, lock=True)
    if row is None:
        raise AppError("NOT_FOUND", 404, "工单不存在")
    if row["student_id"] != student["id"]:
        raise scopes.forbidden("无权访问该工单")
    if row["satisfaction"] is not None:
        raise AppError("ALREADY_RATED", 409, "该工单已评分")
    if row["status"] != "resolved":
        raise AppError("INVALID_REQUEST", 400, "工单尚未解决")

    repository.update_ticket(db, ticket_id, {
        "satisfaction": body.satisfaction,
        "update_time": _now(),
    })
    db.commit()
    return _ticket_out(repository.get_ticket(db, ticket_id))
