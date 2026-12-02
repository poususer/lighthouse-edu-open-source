import json
import math
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError
from app.db.session import get_engine
from app.modules.academic import repository
from app.modules.academic.schemas import (
    ApplicationProgress,
    Deadline,
    DeadlineCompleteRequest,
    DeadlineCreateRequest,
    DeadlineOverview,
    DeadlineOverviewItem,
    DeadlineOverviewStudent,
    DeadlineUpdateRequest,
    GeneralDeadlineOverview,
    ProgressCreateRequest,
    ProgressUpdateRequest,
)
from app.modules.auth.schemas import CurrentUser
from app.modules.notification import service as notification_service
from app.modules.student_service import scopes

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_DEFAULT_REMINDER_DAYS = [7, 3, 1]
_REMINDER_TYPE = "deadline_reminder"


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


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def require_student(db: Session, user: CurrentUser, *, lock: bool = False):
    if user.role_code != "student":
        raise AppError("NOT_A_STUDENT", 403, "当前账号不是学生")
    student = repository.student_by_user(db, user.id, lock=lock)
    if student is None:
        raise AppError("NOT_A_STUDENT", 403, "未找到当前用户的学生档案")
    return student


def _student(db: Session, student_id: int):
    row = repository.student_by_id(db, student_id)
    if row is None:
        raise AppError("STUDENT_NOT_FOUND", 404, "学生不存在")
    return row


def _forbidden(message: str = "无权访问该学生数据") -> AppError:
    return scopes.forbidden(message)


def _ensure_reader(db: Session, user: CurrentUser, student_id: int) -> None:
    if user.role_code == "student":
        own = require_student(db, user)
        if own["id"] != student_id:
            raise _forbidden()
        return
    scopes.ensure_student_scope(db, user, student_id)


def _ensure_progress_writer(db: Session, user: CurrentUser, student, progress) -> None:
    if user.role_code == "admin":
        return
    if user.role_code == "team_leader" and student["class_teacher_id"] == user.id:
        return
    if user.role_code == "employee" and progress["handler_id"] == user.id:
        return
    raise _forbidden("无权修改该申请进度")


def _ensure_deadline_manager(db: Session, user: CurrentUser, student) -> None:
    if user.role_code == "admin":
        return
    if user.role_code == "team_leader" and student["class_teacher_id"] == user.id:
        return
    raise _forbidden("仅班主任或管理员可以维护该学生的学业节点")


def _progress_out(row) -> ApplicationProgress:
    data = dict(row)
    data["ack_time"] = _to_cst(data.get("ack_time"))
    data["acknowledged"] = (
        data.get("ack_time") is not None
        and data.get("ack_stage") == data.get("stage")
        and data.get("ack_next_action") == data.get("next_action")
    )
    return ApplicationProgress.model_validate(data)


def _progress_out_by_id(db: Session, student_id: int, progress_id: int) -> ApplicationProgress:
    for row in repository.list_progress(db, student_id):
        if row["id"] == progress_id:
            return _progress_out(row)
    raise AppError("PROGRESS_NOT_FOUND", 404, "申请进度不存在")


def list_my_progress(db: Session, user: CurrentUser) -> list[ApplicationProgress]:
    student = require_student(db, user)
    return [_progress_out(row)
            for row in repository.list_progress(db, student["id"])]


def list_student_progress(
    db: Session, user: CurrentUser, student_id: int,
) -> list[ApplicationProgress]:
    _student(db, student_id)
    _ensure_reader(db, user, student_id)
    audit.record_read("student_info", student_id)
    return [_progress_out(row)
            for row in repository.list_progress(db, student_id)]


def create_progress(
    db: Session, user: CurrentUser, student_id: int, body: ProgressCreateRequest,
) -> ApplicationProgress:
    if user.role_code in {"manager", "student"}:
        raise _forbidden("无权新建申请进度")
    student = _student(db, student_id)
    if user.role_code == "team_leader" and student["class_teacher_id"] != user.id:
        raise _forbidden("只能给自己名下的学生新建申请")
    if user.role_code not in {"admin", "team_leader", "employee"}:
        raise _forbidden()

    handler_id = user.id
    if user.role_code == "admin" and body.handler_id is not None:
        handler = repository.handler_by_id(db, body.handler_id)
        if (
            handler is None
            or handler["user_type"] != "employee"
            or handler["status"] != "normal"
            or handler["role_code"] != "employee"
        ):
            raise AppError("INVALID_REQUEST", 400, "负责顾问必须是状态正常的普通员工")
        handler_id = body.handler_id

    target_school = _clean(body.target_school)
    if not target_school:
        raise AppError("INVALID_REQUEST", 400, "目标院校不能为空")
    now = _now()
    progress_id = repository.insert_progress(db, {
        "student_id": student_id,
        "target_school": target_school,
        "target_major": _clean(body.target_major),
        "stage": body.stage,
        "progress_detail": _clean(body.progress_detail),
        "deadline": body.deadline,
        "next_action": _clean(body.next_action),
        "handler_id": handler_id,
        "create_time": now,
        "update_time": now,
    })
    db.commit()
    return _progress_out_by_id(db, student_id, progress_id)


def update_progress(
    db: Session, user: CurrentUser, progress_id: int, body: ProgressUpdateRequest,
) -> ApplicationProgress:
    progress = repository.get_progress(db, progress_id)
    if progress is None:
        raise AppError("PROGRESS_NOT_FOUND", 404, "申请进度不存在")
    audit.record_read("application_progress", progress_id, action="update")
    student = _student(db, progress["student_id"])
    _ensure_progress_writer(db, user, student, progress)

    values = body.model_dump(exclude_unset=True)
    if "stage" in values and values["stage"] is None:
        raise AppError("INVALID_REQUEST", 400, "申请阶段不能为空")
    if "target_school" in values:
        school = _clean(values["target_school"])
        if not school:
            raise AppError("INVALID_REQUEST", 400, "目标院校不能为空")
        values["target_school"] = school
    if "target_major" in values:
        values["target_major"] = _clean(values["target_major"])
    if "progress_detail" in values:
        values["progress_detail"] = _clean(values["progress_detail"])
    if "next_action" in values:
        values["next_action"] = _clean(values["next_action"])
    if values:
        values["update_time"] = _now()
        repository.update_progress(db, progress_id, values)
        db.commit()
    return _progress_out_by_id(db, progress["student_id"], progress_id)


def acknowledge_progress(
    db: Session, user: CurrentUser, progress_id: int,
) -> ApplicationProgress:
    student = require_student(db, user)
    progress = repository.get_progress(db, progress_id)
    if progress is None or progress["student_id"] != student["id"]:
        raise AppError("PROGRESS_NOT_FOUND", 404, "申请进度不存在")
    audit.record_read("application_progress", progress_id, action="acknowledge")
    repository.update_progress(db, progress_id, {
        "ack_stage": progress["stage"],
        "ack_next_action": progress["next_action"],
        "ack_time": _now(),
        "ack_user_id": user.id,
    })
    db.commit()
    return _progress_out_by_id(db, student["id"], progress_id)


# ---------------- 学业节点 ----------------

def _deadline_out(row, now: datetime) -> Deadline:
    data = dict(row)
    deadline = _to_cst(data["deadline"])
    completion_done = bool(data.get("completion_done"))
    if completion_done or data.get("status") == "done":
        status = "done"
    elif deadline is not None and deadline <= now:
        status = "missed"
    elif data.get("status") == "reminded":
        status = "reminded"
    else:
        status = "pending"
    return Deadline(
        id=data["id"],
        student_id=data.get("student_id"),
        deadline_type=data["deadline_type"],
        title=data["title"],
        description=data.get("description"),
        deadline=deadline,
        status=status,
        source="general" if data.get("student_id") is None else "personal",
        done_time=_to_cst(data.get("completion_done_time")) if completion_done else None,
        reminder_enabled=(
            True if data.get("reminder_enabled") is None
            else bool(data["reminder_enabled"])
        ),
        reminder_days=_parse_reminder_days(data.get("reminder_days")),
    )


def _deadlines_out(db: Session, student_id: int, status: str | None) -> list[Deadline]:
    now = datetime.now(_CST)
    items = [_deadline_out(row, now)
             for row in repository.list_deadlines(db, student_id)]
    if status is not None:
        items = [item for item in items if item.status == status]
    return items


def list_my_deadlines(
    db: Session, user: CurrentUser, status: str | None,
) -> list[Deadline]:
    student = require_student(db, user)
    return _deadlines_out(db, student["id"], status)


def list_student_deadlines(
    db: Session, user: CurrentUser, student_id: int, status: str | None,
) -> list[Deadline]:
    _student(db, student_id)
    _ensure_reader(db, user, student_id)
    return _deadlines_out(db, student_id, status)


def _parse_reminder_days(value) -> list[int]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return list(_DEFAULT_REMINDER_DAYS)
    if not isinstance(value, list):
        return list(_DEFAULT_REMINDER_DAYS)
    days: set[int] = set()
    for item in value:
        try:
            day = int(item)
        except (TypeError, ValueError):
            continue
        if 1 <= day <= 365:
            days.add(day)
    return sorted(days, reverse=True)


def _deadline_values(body: DeadlineCreateRequest | DeadlineUpdateRequest,
                     *, creating: bool) -> dict:
    values: dict = {}
    if creating:
        title = _clean(body.title)
        if not title:
            raise AppError("INVALID_REQUEST", 400, "节点名称不能为空")
        values["title"] = title
        values["deadline_type"] = body.deadline_type
        values["deadline"] = _to_db_time(body.deadline)
    else:
        if body.title is not None:
            title = _clean(body.title)
            if not title:
                raise AppError("INVALID_REQUEST", 400, "节点名称不能为空")
            values["title"] = title
        if body.deadline_type is not None:
            values["deadline_type"] = body.deadline_type
        if body.deadline is not None:
            values["deadline"] = _to_db_time(body.deadline)
    if creating or "description" in body.model_fields_set:
        values["description"] = _clean(body.description)
    if creating or "reminder_enabled" in body.model_fields_set:
        values["reminder_enabled"] = 1 if body.reminder_enabled else 0
    if creating or "reminder_days" in body.model_fields_set:
        days = _parse_reminder_days(body.reminder_days)
        values["reminder_days"] = json.dumps(days)
    return values


def add_template_deadlines(
    db: Session,
    *,
    student_id: int,
    template_id: int,
    items: list[dict],
    base_date: date,
) -> tuple[int, int]:
    """套用节点模板；按标题跳过学生已有个人节点，返回 (新增数, 跳过数)。"""
    existing = {
        (row["title"] or "").strip()
        for row in repository.list_deadlines(db, student_id)
        if row["student_id"] == student_id
    }
    now = _now()
    inserted = skipped = 0
    for item in items:
        title = (item.get("title") or "").strip()
        if title in existing:
            skipped += 1
            continue
        deadline_at = datetime.combine(base_date, time(23, 59))
        deadline_at += timedelta(days=int(item.get("offset_days") or 0))
        repository.insert_deadline(db, {
            "student_id": student_id,
            "deadline_type": item["deadline_type"],
            "title": title,
            "description": _clean(item.get("description")),
            "deadline": deadline_at,
            "reminder_enabled": 1 if item.get("reminder_enabled", True) else 0,
            "reminder_days": json.dumps(
                _parse_reminder_days(item.get("reminder_days"))
            ),
            "template_id": template_id,
            "status": "pending",
            "create_time": now,
            "update_time": now,
        })
        existing.add(title)
        inserted += 1
    db.commit()
    return inserted, skipped


def create_general_deadline(
    db: Session, user: CurrentUser, body: DeadlineCreateRequest,
) -> Deadline:
    if user.role_code != "admin":
        raise _forbidden("仅管理员可以新建通用 DDL")
    now = _now()
    values = _deadline_values(body, creating=True)
    values.update({
        "student_id": None,
        "status": "pending",
        "create_time": now,
        "update_time": now,
    })
    deadline_id = repository.insert_deadline(db, values)
    db.commit()
    now_aware = datetime.now(_CST)
    return _deadline_out(repository.get_deadline(db, deadline_id), now_aware)


def create_student_deadline(
    db: Session, user: CurrentUser, student_id: int, body: DeadlineCreateRequest,
) -> Deadline:
    if user.role_code in {"manager", "employee", "student"}:
        raise _forbidden("仅班主任或管理员可以新建个人节点")
    student = _student(db, student_id)
    _ensure_deadline_manager(db, user, student)
    now = _now()
    values = _deadline_values(body, creating=True)
    values.update({
        "student_id": student_id,
        "status": "pending",
        "create_time": now,
        "update_time": now,
    })
    deadline_id = repository.insert_deadline(db, values)
    db.commit()
    now_aware = datetime.now(_CST)
    return _deadline_out(
        next(row for row in repository.list_deadlines(db, student_id)
             if row["id"] == deadline_id),
        now_aware,
    )


def update_deadline(
    db: Session, user: CurrentUser, deadline_id: int, body: DeadlineUpdateRequest,
) -> Deadline:
    row = repository.get_deadline(db, deadline_id)
    if row is None:
        raise AppError("DEADLINE_NOT_FOUND", 404, "学业节点不存在")
    if row["student_id"] is None:
        if user.role_code != "admin":
            raise _forbidden("仅管理员可以修改通用 DDL")
    else:
        student = _student(db, row["student_id"])
        _ensure_deadline_manager(db, user, student)
    values = _deadline_values(body, creating=False)
    if values:
        values["update_time"] = _now()
        repository.update_deadline(db, deadline_id, values)
        db.commit()
    now = datetime.now(_CST)
    if row["student_id"] is None:
        return _deadline_out(repository.get_deadline(db, deadline_id), now)
    return _deadline_out(
        next(item for item in repository.list_deadlines(db, row["student_id"])
             if item["id"] == deadline_id),
        now,
    )


def complete_deadline(
    db: Session, user: CurrentUser, student_id: int, deadline_id: int,
    body: DeadlineCompleteRequest,
) -> Deadline:
    if user.role_code == "student":
        raise _forbidden("学生不能标记节点完成")
    student = _student(db, student_id)
    _ensure_deadline_manager(db, user, student)
    row = repository.get_deadline(db, deadline_id)
    if row is None or row["student_id"] not in (None, student_id):
        raise AppError("DEADLINE_NOT_FOUND", 404, "学业节点不存在")

    now = _now()
    done = 1 if body.done else 0
    values = {
        "done": done,
        "done_by": user.id if body.done else None,
        "done_time": now if body.done else None,
        "update_time": now,
    }
    completion = repository.get_completion(db, deadline_id, student_id)
    if completion is None:
        values.update({
            "deadline_id": deadline_id,
            "student_id": student_id,
            "create_time": now,
        })
        repository.insert_completion(db, values)
    else:
        repository.update_completion(db, completion["id"], values)
    db.commit()
    return _deadline_out(
        next(item for item in repository.list_deadlines(db, student_id)
             if item["id"] == deadline_id),
        datetime.now(_CST),
    )


# ---------------- 跨学生节点总览 ----------------

def _overview_general(
    db: Session, scope, now: datetime, time_range: str,
    deadline_type: str | None, incomplete_only: bool,
) -> list[GeneralDeadlineOverview]:
    rows = repository.list_general_deadlines(db, deadline_type=deadline_type)
    if not rows:
        return []
    students = repository.list_visible_active_students(db, scope=scope)
    total_count = len(students)
    student_ids = [row["student_id"] for row in students]
    done_by_deadline: dict[int, set[int]] = {}
    for pair in repository.list_done_completions(
        db,
        deadline_ids=[row["deadline_id"] for row in rows],
        student_ids=student_ids,
    ):
        done_by_deadline.setdefault(pair.deadline_id, set()).add(pair.student_id)

    items: list[GeneralDeadlineOverview] = []
    for row in rows:
        deadline_id = row["deadline_id"]
        # A node marked done globally completes it for every visible student.
        if row["status"] == "done":
            completed_ids = set(student_ids)
        else:
            completed_ids = done_by_deadline.get(deadline_id, set())
        completed_count = len(completed_ids)
        incomplete = [
            DeadlineOverviewStudent(
                student_id=s["student_id"],
                student_name=s["student_name"] or f"学生#{s['student_id']}",
            )
            for s in students
            if s["student_id"] not in completed_ids
        ]

        deadline_at = row["deadline"]
        if time_range == "overdue":
            if not (deadline_at <= now and incomplete):
                continue
        elif time_range == "week":
            if not (now <= deadline_at <= now + timedelta(days=7)):
                continue
        elif time_range == "month":
            if not (now <= deadline_at <= now + timedelta(days=30)):
                continue
        if incomplete_only and completed_count == total_count:
            continue

        items.append(GeneralDeadlineOverview(
            deadline_id=deadline_id,
            deadline_type=row["deadline_type"],
            title=row["title"],
            deadline=_to_cst(deadline_at),
            completed_count=completed_count,
            total_count=total_count,
            incomplete_students=incomplete,
        ))
    return items


def get_deadline_overview(
    db: Session, user: CurrentUser, *,
    time_range: str, deadline_type: str | None, incomplete_only: bool,
    page: int, page_size: int,
) -> DeadlineOverview:
    if user.role_code == "student":
        raise _forbidden("学生端已有自己的节点页")
    scope = scopes.student_ids_for(user)
    now = _now()
    total = repository.count_student_deadline_overview(
        db, scope=scope, now=now, time_range=time_range,
        deadline_type=deadline_type, incomplete_only=incomplete_only,
    )
    rows = repository.list_student_deadline_overview(
        db, scope=scope, now=now, time_range=time_range,
        deadline_type=deadline_type, incomplete_only=incomplete_only,
        offset=(page - 1) * page_size, limit=page_size,
    )
    items = [
        DeadlineOverviewItem(
            deadline_id=row["deadline_id"],
            student_id=row["student_id"],
            student_name=row["student_name"] or f"学生#{row['student_id']}",
            deadline_type=row["deadline_type"],
            title=row["title"],
            deadline=_to_cst(row["deadline"]),
            status=row["status"],
            done_time=_to_cst(row["done_time"]),
        )
        for row in rows
    ]
    general = _overview_general(
        db, scope, now, time_range, deadline_type, incomplete_only)
    audit.record_read("academic_deadline_overview")
    return DeadlineOverview(
        page=page, page_size=page_size, total=total, items=items, general=general,
    )


# ---------------- 到期站内提醒 ----------------

def _send_reminders(db: Session) -> int:
    now = datetime.now(_CST)
    db_now = now.replace(tzinfo=None)
    deadlines = repository.list_all_deadlines(db)
    students = repository.list_students(db)
    sent = 0
    for deadline in deadlines:
        if deadline["reminder_enabled"] is not None and not int(deadline["reminder_enabled"]):
            continue
        if deadline["status"] == "done":
            continue
        deadline_at = _to_cst(deadline["deadline"])
        if deadline_at is None or deadline_at <= now:
            continue
        remaining = (deadline_at - now).total_seconds()

        if deadline["student_id"] is None:
            targets = [student for student in students
                       if student["status"] not in {"graduated", "withdrawn"}]
        else:
            target = repository.student_by_id(db, deadline["student_id"])
            targets = [target] if target is not None else []

        deadline_sent = False
        for student in targets:
            completion = repository.get_completion(db, deadline["id"], student["id"])
            if completion is not None and completion["done"]:
                continue
            applicable = [
                days_before
                for days_before in _parse_reminder_days(deadline["reminder_days"])
                if remaining <= days_before * 86400
            ]
            pending = [
                days_before
                for days_before in applicable
                if not repository.reminder_sent(
                    db, deadline["id"], student["id"], days_before)
            ]
            if not pending:
                continue
            # 每轮每学生只发最接近的未处理档；更早的档期记为 skipped，下轮不再补发。
            chosen = min(pending)
            for days_before in pending:
                if days_before == chosen:
                    continue
                repository.insert_reminder(db, {
                    "deadline_id": deadline["id"],
                    "student_id": student["id"],
                    "days_before": days_before,
                    "status": "skipped",
                    "create_time": db_now,
                })
            repository.insert_reminder(db, {
                "deadline_id": deadline["id"],
                "student_id": student["id"],
                "days_before": chosen,
                "status": "sent",
                "create_time": db_now,
            })
            days_left = max(1, math.ceil(remaining / 86400))
            deadline_text = deadline_at.astimezone(_CST).strftime("%Y年%m月%d日 %H:%M")
            notification_service.notify(
                student["user_id"],
                _REMINDER_TYPE,
                f"学业节点提醒：{deadline['title']}"[:255],
                f"「{deadline['title']}」将在 {deadline_text} 截止，还有 {days_left} 天，请及时完成。",
                "academic_deadline",
                deadline["id"],
                db=db,
            )
            sent += 1
            deadline_sent = True
        if deadline_sent and deadline["status"] == "pending":
            repository.update_deadline(db, deadline["id"], {
                "status": "reminded",
                "update_time": db_now,
            })
    return sent


def run_deadline_reminders(db: Session | None = None) -> int:
    """Send due deadline reminders; safe to call repeatedly (deduplicated in DB)."""
    if db is not None:
        return _send_reminders(db)
    with Session(get_engine()) as session, session.begin():
        return _send_reminders(session)
