from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import audit, sorting
from app.core.errors import AppError
from app.modules.academic import repository as academic_repository
from app.modules.academic import service as academic_service
from app.modules.auth import repository as auth_repository
from app.modules.auth.schemas import CurrentUser
from app.modules.notification import service as notifications
from app.modules.todo import service as todos
from app.modules.psych import repository
from app.modules.psych.schemas import (
    AlertStatus,
    PsychAlert,
    PsychAlertPage,
    PsychAlertUpdateRequest,
    PsychProfile,
    PsychRecordBrief,
    PsychRecordRequest,
    PsychRecordResult,
    RiskLevel,
)

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_RISK_RANK = {"low": 0, "medium": 1, "high": 2}
TRIGGER_REASON_LIMIT = 30


def _now() -> datetime:
    return datetime.now(_CST).replace(tzinfo=None, microsecond=0)


def _to_cst(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value.astimezone(_CST)


def _forbidden(message: str) -> AppError:
    return AppError("FORBIDDEN", 403, message, {"required_role": "team_leader"})


def _require_staff(user: CurrentUser) -> None:
    if user.role_code == "student":
        raise _forbidden("该接口仅限员工")


def _dept_ids(user: CurrentUser):
    if user.department:
        return repository.department_ids(user.department)
    return [user.id]


def _scope_conditions(user: CurrentUser) -> list:
    alert = repository.psych_alert
    if user.role_code == "admin":
        return []
    if user.role_code == "manager":
        ids = _dept_ids(user)
        return [or_(
            alert.c.teacher_id.in_(ids),
            alert.c.student_id.in_(select(academic_repository.student_info.c.id).where(
                academic_repository.student_info.c.class_teacher_id.in_(ids),
            )),
        )]
    if user.role_code == "team_leader":
        return [or_(
            alert.c.teacher_id == user.id,
            alert.c.student_id.in_(select(academic_repository.student_info.c.id).where(
                academic_repository.student_info.c.class_teacher_id == user.id,
            )),
        )]
    return [alert.c.teacher_id == user.id]


def _can_view_alert(db: Session, user: CurrentUser, alert_id: int) -> bool:
    stmt = select(repository.psych_alert.c.id).where(
        repository.psych_alert.c.id == alert_id,
        *_scope_conditions(user),
    )
    return db.execute(stmt).first() is not None


def _can_view_student_psych(db: Session, user: CurrentUser, student_id: int) -> bool:
    if user.role_code == "admin":
        return True
    student = academic_repository.student_info
    alert = repository.psych_alert
    if user.role_code == "manager":
        ids = _dept_ids(user)
        class_ok = db.execute(select(student.c.id).where(
            student.c.id == student_id, student.c.class_teacher_id.in_(ids),
        )).first()
        alert_ok = db.execute(select(alert.c.id).where(
            alert.c.student_id == student_id, alert.c.teacher_id.in_(ids),
        )).first()
        return class_ok is not None or alert_ok is not None
    if (
        user.role_code in {"team_leader", "employee"}
        and repository.class_teacher_id_for(db, student_id) == user.id
    ):
        return True
    return db.execute(select(alert.c.id).where(
        alert.c.student_id == student_id, alert.c.teacher_id == user.id,
    )).first() is not None


def _alert_out(row, *, truncate: bool) -> PsychAlert:
    data = dict(row)
    reason = data.get("trigger_reason") or ""
    if truncate and len(reason) > TRIGGER_REASON_LIMIT:
        data["trigger_reason"] = reason[:TRIGGER_REASON_LIMIT] + "…"
    data["create_time"] = _to_cst(data["create_time"])
    return PsychAlert.model_validate(data)


def _profile_out(db: Session, user: CurrentUser, student_id: int) -> PsychProfile:
    profile = repository.get_profile(db, student_id)
    base = dict(profile) if profile is not None else {"student_id": student_id, "risk_level": "low"}
    base["last_interaction_time"] = _to_cst(base.get("last_interaction_time"))
    base["records"] = [
        PsychRecordBrief.model_validate(dict(row))
        for row in repository.recent_records(db, student_id)
    ]
    base["alerts"] = [
        _alert_out(row, truncate=False) for row in repository.open_alerts(db, student_id, _scope_conditions(user))
    ]
    return PsychProfile.model_validate(base)


def _assign_alert(db: Session, student_user_id: int, teacher_id: int, alert_id: int) -> None:
    name = repository.user_name(db, student_user_id) or "学生"
    todos.create_todo(teacher_id, "custom", f"心理关注：{name}", related_type="psych_alert",
                      related_id=alert_id, priority="urgent", db=db)
    notifications.notify(teacher_id, notifications.PSYCH_ALERT, "学生关怀提醒", "有一位学生需要关注，请查看待办。",
                         "psych_alert", alert_id, db=db)


def log_record(
    db: Session, user: CurrentUser, body: PsychRecordRequest,
) -> PsychRecordResult:
    student = academic_service.require_student(db, user, lock=True)
    content = (body.content or "").strip()
    if not content:
        raise AppError("INVALID_REQUEST", 400, "记录摘要不能为空")

    new_risk = body.risk_level or "low"
    now = _now()
    record_id = repository.insert_record(db, {
        "student_id": student["id"],
        "emotion_tag": body.emotion_tag,
        "emotion_score": body.emotion_score,
        "interaction_content": content,
        "trigger_keywords": body.trigger_keywords,
        "record_date": now.date(),
        "create_time": now,
    })

    profile = repository.get_profile(db, student["id"], lock=True)
    if profile is None:
        effective = new_risk
        repository.insert_profile(db, {
            "student_id": student["id"],
            "latest_emotion_tag": body.emotion_tag,
            "emotion_score": body.emotion_score,
            "last_interaction_time": now,
            "risk_level": effective,
            "create_time": now,
            "update_time": now,
        })
    else:
        effective = max(
            (profile["risk_level"], new_risk), key=lambda value: _RISK_RANK[value],
        )
        repository.update_profile(db, student["id"], {
            "latest_emotion_tag": body.emotion_tag,
            "emotion_score": body.emotion_score,
            "last_interaction_time": now,
            "risk_level": effective,
            "update_time": now,
        })

    alert_id = None
    teacher_id = student["class_teacher_id"]
    if new_risk == "high":
        alert_id = repository.insert_alert(db, {
            "student_id": student["id"],
            "trigger_reason": content,
            "risk_level": "high",
            "status": "pending",
            "teacher_id": teacher_id,
            "create_time": now,
            "update_time": now,
        })
    if alert_id is not None and teacher_id is not None:
        _assign_alert(db, student["user_id"], teacher_id, alert_id)
    db.commit()
    return PsychRecordResult(
        record_id=record_id,
        alert_created=alert_id is not None,
        alert_id=alert_id,
        risk_level=effective,
    )


def list_alerts(
    db: Session,
    user: CurrentUser,
    *,
    status: AlertStatus | None,
    risk_level: RiskLevel | None,
    page: int,
    page_size: int,
    sort: str | None = None,
) -> PsychAlertPage:
    audit.record_read("psych_alert_list")
    _require_staff(user)
    conditions = _scope_conditions(user)
    if status is not None:
        conditions.append(repository.psych_alert.c.status == status)
    if risk_level is not None:
        conditions.append(repository.psych_alert.c.risk_level == risk_level)

    total = repository.count_alerts(db, conditions)
    order = sorting.parse_sort(sort, ("risk_level", "create_time"))
    rows = repository.list_alerts(db, conditions, (page - 1) * page_size, page_size,
                                  sort=order)
    return PsychAlertPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[_alert_out(row, truncate=True) for row in rows],
    )


def update_alert(
    db: Session, user: CurrentUser, alert_id: int, body: PsychAlertUpdateRequest,
) -> PsychAlert:
    _require_staff(user)
    row = repository.get_alert(db, alert_id, lock=True)
    if row is None:
        raise AppError("NOT_FOUND", 404, "预警不存在")
    if not _can_view_alert(db, user, alert_id):
        raise _forbidden("无权访问该预警")
    if user.role_code not in ("manager", "admin") and row["teacher_id"] != user.id:
        raise _forbidden("该操作仅限负责老师、经理或管理员")
    if row["status"] in ("resolved", "dismissed"):
        raise AppError("ALREADY_CLOSED", 409, "该预警已关闭")

    target = body.status
    record = (body.follow_record or "").strip()
    if not record:
        raise AppError("INVALID_REQUEST", 400, "跟进记录不能为空")
    if target == "dismissed" and user.role_code not in ("manager", "admin"):
        raise _forbidden("只有经理或管理员可以忽略预警")

    values: dict = {"status": target, "update_time": _now()}
    if body.teacher_id is not None:
        if user.role_code not in ("manager", "admin"):
            raise _forbidden("只有经理或管理员可以改派负责老师")
        target_user = auth_repository.by_id(db, body.teacher_id)
        if (target_user is None or target_user["status"] != "normal"
                or target_user["user_type"] == "student"):
            raise AppError("INVALID_REQUEST", 400, "负责老师必须是状态正常的员工")
        if user.role_code == "manager" and (not user.department or user.department != target_user["department"]):
            raise _forbidden("只能改派给本部门老师")
        values["teacher_id"] = body.teacher_id
    values["follow_record"] = (
        f"{row['follow_record']}\n{record}" if row["follow_record"] else record
    )
    if target == "resolved":
        values["resolved_time"] = values["update_time"]

    repository.update_alert(db, alert_id, values)
    reassigned = body.teacher_id is not None and body.teacher_id != row["teacher_id"]
    if target in ("resolved", "dismissed") or reassigned:
        todos.complete_related(db, "psych_alert", alert_id)
    if target == "following" and reassigned:
        student = academic_repository.student_by_id(db, row["student_id"])
        _assign_alert(db, student["user_id"], body.teacher_id, alert_id)
    db.commit()
    return _alert_out(repository.get_alert(db, alert_id), truncate=True)


def get_profile(db: Session, user: CurrentUser, student_id: int) -> PsychProfile:
    audit.record_read("student_psych_profile", student_id)
    _require_staff(user)
    if academic_repository.student_by_id(db, student_id) is None:
        raise AppError("NOT_FOUND", 404, "学生不存在")
    if not _can_view_student_psych(db, user, student_id):
        raise _forbidden("无权访问该学生心理画像")
    return _profile_out(db, user, student_id)
