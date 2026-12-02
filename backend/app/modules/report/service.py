from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import sorting
from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.notification import service as notification_service
from app.modules.report import repository
from app.modules.report.schemas import (
    AiDailyReportRequest,
    DailyReport,
    DailyReportCreateRequest,
    DailyReportHistory,
    DailyReportHistoryItem,
    DailyReportPage,
    DailyReportSummary,
    DailyReportUpdateRequest,
    PendingEmployee,
    ReportStatus,
)

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_WINDOW_DAYS = 7
_RISK_LIMIT = 20
_REVISION_WINDOW = timedelta(hours=24)
_CONTENT_FIELDS = ("content", "key_progress", "risks", "next_plan")


def _now() -> datetime:
    return datetime.now(_CST).replace(tzinfo=None)


def _today() -> date:
    return datetime.now(_CST).date()


def _to_cst(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value.astimezone(_CST)


def _is_revision_open(row, now: datetime) -> bool:
    deadline = row["revision_deadline"]
    return row["status"] == "submitted" and deadline is not None and deadline > now


def _can_reopen(row, user: CurrentUser, now: datetime) -> bool:
    if row["status"] != "submitted":
        return False
    deadline = row["revision_deadline"]
    if deadline is not None and deadline > now:
        return False
    if user.role_code == "admin":
        return True
    return user.role_code == "manager" and row["employee_id"] != user.id


def _clean_list(values) -> list[str]:
    if not values:
        return []
    result: list[str] = []
    for value in values:
        text = value.strip() if isinstance(value, str) else ""
        if text:
            result.append(text)
    return result


def _normalized_content(values) -> dict:
    return {
        "content": (values.get("content") or "").strip(),
        "key_progress": _clean_list(values.get("key_progress")),
        "risks": _clean_list(values.get("risks")),
        "next_plan": (values.get("next_plan") or "").strip(),
    }


def _candidate_values(row, values: dict) -> dict:
    candidate = dict(row)
    for field in _CONTENT_FIELDS:
        if field in values:
            candidate[field] = values[field]
    return candidate


def _snapshot_values(row) -> dict:
    return {
        field: row.get(field)
        for field in ("raw_content", "content", "key_progress", "risks", "next_plan")
    }


def _check_report_date(report_date: date) -> None:
    today = _today()
    earliest = today - timedelta(days=_WINDOW_DAYS)
    if report_date > today or report_date < earliest:
        raise AppError(
            "INVALID_REPORT_DATE",
            400,
            "日报日期只能是今天或过去 7 天内",
            {"min": earliest.isoformat(), "max": today.isoformat()},
        )


def _report_out(row, user: CurrentUser, now: datetime | None = None) -> DailyReport:
    now = now or _now()
    data = dict(row)
    for field in ("create_time", "first_submitted_time", "revision_deadline",
                  "last_modified_time"):
        data[field] = _to_cst(data.get(field))
    data["version_count"] = data.get("version_count") or 0
    data["can_revise"] = (
        row["employee_id"] == user.id and _is_revision_open(row, now)
    )
    data["can_reopen"] = _can_reopen(row, user, now)
    return DailyReport.model_validate(data)


def _repeat_create(
    db: Session, row, fields: dict, user: CurrentUser,
) -> tuple[DailyReport, bool]:
    row = repository.get_report_locked(db, row["id"])
    if row["status"] == "submitted":
        raise AppError("REPORT_SUBMITTED", 409, "当日日报已提交，不能再修改")
    repository.update_report(db, row["id"], fields)
    db.commit()
    return _report_out(repository.get_report(db, row["id"]), user), False


def create_report(
    db: Session, user: CurrentUser, body: DailyReportCreateRequest,
) -> tuple[DailyReport, bool]:
    report_date = body.report_date or _today()
    _check_report_date(report_date)

    fields = {"raw_content": body.raw_content, "content": body.raw_content}
    if isinstance(body, AiDailyReportRequest):
        fields.update(body.model_dump(exclude={"report_date"}, exclude_none=True))

    existing = repository.find_by_date(db, user.id, report_date)
    if existing is not None:
        return _repeat_create(db, existing, fields, user)

    values = {
        "employee_id": user.id,
        "report_date": report_date,
        **fields,
        "status": "draft",
        "create_time": _now(),
    }
    try:
        report_id = repository.insert_report(db, values)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = repository.find_by_date(db, user.id, report_date)
        if existing is None:
            raise
        return _repeat_create(db, existing, fields, user)
    return _report_out(repository.get_report(db, report_id), user), True


def _list_conditions(user: CurrentUser) -> list:
    report = repository.employee_daily_report
    if user.role_code == "admin":
        return []
    if user.role_code == "manager" and user.department:
        colleagues = select(repository.sys_user.c.id).where(
            repository.sys_user.c.department == user.department,
            repository.sys_user.c.user_type == "employee",
        )
        return [or_(report.c.employee_id == user.id,
                    report.c.employee_id.in_(colleagues))]
    return [report.c.employee_id == user.id]


def list_reports(
    db: Session,
    user: CurrentUser,
    *,
    employee_id: int | None,
    from_date: date | None,
    to_date: date | None,
    status: ReportStatus | None,
    page: int,
    page_size: int,
    sort: str | None = None,
) -> DailyReportPage:
    report = repository.employee_daily_report
    conditions = _list_conditions(user)
    if employee_id is not None:
        conditions.append(report.c.employee_id == employee_id)
    if from_date is not None:
        conditions.append(report.c.report_date >= from_date)
    if to_date is not None:
        conditions.append(report.c.report_date <= to_date)
    if status is not None:
        conditions.append(report.c.status == status)

    total = repository.count_reports(db, conditions)
    order = sorting.parse_sort(sort, ("report_date",))
    rows = repository.list_reports(db, conditions, (page - 1) * page_size, page_size,
                                   sort=order)
    now = _now()
    return DailyReportPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[_report_out(row, user, now) for row in rows],
    )


def _can_view(db: Session, user: CurrentUser, row) -> bool:
    if user.role_code == "admin" or row["employee_id"] == user.id:
        return True
    if user.role_code == "manager" and user.department:
        return repository.get_employee_department(db, row["employee_id"]) == user.department
    return False


def get_report(db: Session, user: CurrentUser, report_id: int) -> DailyReport:
    row = repository.get_report(db, report_id)
    if row is None:
        raise AppError("REPORT_NOT_FOUND", 404, "日报不存在")
    if not _can_view(db, user, row):
        raise AppError("FORBIDDEN", 403, "无权查看该日报")
    return _report_out(row, user)


def _insert_version(
    db: Session,
    row,
    *,
    action: str,
    actor_employee_id: int,
    now: datetime,
    version_no: int | None,
    reopen_until: datetime | None = None,
) -> None:
    values = {
        "report_id": row["id"],
        "version_no": version_no,
        "action": action,
        "actor_employee_id": actor_employee_id,
        "reopen_until": reopen_until,
        "create_time": now,
    }
    if action != "reopened":
        values.update(_snapshot_values(row))
    repository.insert_history(db, values)


def _ensure_content_version(db: Session, row, now: datetime) -> int:
    max_version = repository.get_max_version_no(db, row["id"])
    if max_version is not None:
        return max_version
    repository.insert_history(db, {
        "report_id": row["id"],
        "version_no": 1,
        "action": "legacy",
        "actor_employee_id": row["employee_id"],
        "create_time": row["create_time"] or now,
        **_snapshot_values(row),
    })
    repository.update_report(db, row["id"], {"version_count": 1})
    return 1


def _notify_revision(db: Session, row, now: datetime) -> None:
    department = repository.get_employee_department(db, row["employee_id"])
    if not department:
        return
    manager_ids = repository.list_department_manager_ids(
        db, department, exclude_employee_id=row["employee_id"],
    )
    if not manager_ids:
        return
    employee_name = (
        repository.get_employee_name(db, row["employee_id"])
        or f"员工 #{row['employee_id']}"
    )
    report_date = row["report_date"]
    date_text = report_date.isoformat() if hasattr(report_date, "isoformat") else str(report_date)
    content = f"{employee_name}修改了 {date_text} 的已提交日报。"
    for manager_id in manager_ids:
        notification_service.notify(
            manager_id,
            notification_service.REPORT_REVISED,
            "日报修改提醒",
            content,
            related_type="daily_report",
            related_id=row["id"],
            db=db,
        )


def _apply_submitted_revision(
    db: Session,
    row,
    user: CurrentUser,
    values: dict,
    now: datetime,
) -> bool:
    candidate = _candidate_values(row, values)
    content = candidate.get("content") or ""
    if not content.strip():
        raise AppError("INVALID_REQUEST", 400, "修改后的日报正文不能为空")
    if _normalized_content(candidate) == _normalized_content(row):
        return False

    max_version = repository.get_max_version_no(db, row["id"])
    if max_version is None:
        max_version = _ensure_content_version(db, row, now)
    version_no = max_version + 1
    updates = {
        field: values[field]
        for field in _CONTENT_FIELDS
        if field in values
    }
    updates.update({
        "version_count": version_no,
        "last_modified_time": now,
    })
    repository.update_report(db, row["id"], updates)
    _insert_version(
        db,
        candidate,
        action="revised",
        actor_employee_id=user.id,
        now=now,
        version_no=version_no,
    )
    _notify_revision(db, row, now)
    return True


def _submit_draft(
    db: Session,
    row,
    user: CurrentUser,
    values: dict,
    now: datetime,
) -> None:
    candidate = _candidate_values(row, values)
    content = candidate.get("content") or ""
    if not content.strip():
        raise AppError("INVALID_REQUEST", 400, "提交日报时 content 不能为空")
    updates = {
        field: values[field]
        for field in _CONTENT_FIELDS
        if field in values
    }
    updates.update({
        "status": "submitted",
        "first_submitted_time": now,
        "revision_deadline": now + _REVISION_WINDOW,
        "version_count": 1,
        "last_modified_time": now,
    })
    repository.update_report(db, row["id"], updates)
    _insert_version(
        db,
        candidate,
        action="submitted",
        actor_employee_id=user.id,
        now=now,
        version_no=1,
    )


def update_report(
    db: Session, user: CurrentUser, report_id: int, body: DailyReportUpdateRequest,
) -> DailyReport:
    now = _now()
    row = repository.get_report_locked(db, report_id)
    if row is None:
        raise AppError("REPORT_NOT_FOUND", 404, "日报不存在")
    if row["employee_id"] != user.id:
        raise AppError("FORBIDDEN", 403, "只能修改自己的日报")

    values = body.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise AppError("INVALID_REQUEST", 400, "更新字段不能为 null")
    if not values:
        return _report_out(row, user, now)

    if row["status"] == "submitted":
        if values.get("status") == "draft":
            raise AppError("REPORT_SUBMITTED", 409, "已提交日报不能改回草稿")
        if not _is_revision_open(row, now):
            raise AppError(
                "REPORT_REVISION_EXPIRED", 409, "已超过可修改时间，请联系主管退回",
            )
        changed = _apply_submitted_revision(db, row, user, values, now)
        if not changed:
            return _report_out(row, user, now)
    elif values.get("status") == "submitted":
        _submit_draft(db, row, user, values, now)
    else:
        repository.update_report(db, report_id, values)

    db.commit()
    return _report_out(repository.get_report(db, report_id), user, now)


def list_history(
    db: Session, user: CurrentUser, report_id: int,
) -> DailyReportHistory:
    get_report(db, user, report_id)
    items = []
    for entry in repository.list_history(db, report_id):
        data = dict(entry)
        data["actor_name"] = data.get("actor_name") or f"#{data['actor_employee_id']}"
        data["reopen_until"] = _to_cst(data.get("reopen_until"))
        data["create_time"] = _to_cst(data["create_time"])
        items.append(DailyReportHistoryItem.model_validate(data))
    return DailyReportHistory(items=items)


def reopen_report(db: Session, user: CurrentUser, report_id: int) -> DailyReport:
    now = _now()
    row = repository.get_report_locked(db, report_id)
    if row is None:
        raise AppError("REPORT_NOT_FOUND", 404, "日报不存在")

    allowed = user.role_code == "admin" or (
        user.role_code == "manager"
        and user.department
        and row["employee_id"] != user.id
        and repository.get_employee_department(db, row["employee_id"]) == user.department
    )
    if not allowed:
        raise AppError("FORBIDDEN", 403, "无权退回该日报")
    if row["status"] != "submitted":
        raise AppError("REPORT_NOT_SUBMITTED", 409, "只有已提交日报可以退回")
    if _is_revision_open(row, now):
        raise AppError("REPORT_REVISION_ACTIVE", 409, "该日报仍在可修改时间内")

    _ensure_content_version(db, row, now)
    deadline = now + _REVISION_WINDOW
    repository.update_report(db, report_id, {"revision_deadline": deadline})
    _insert_version(
        db,
        row,
        action="reopened",
        actor_employee_id=user.id,
        now=now,
        version_no=None,
        reopen_until=deadline,
    )
    db.commit()
    return _report_out(repository.get_report(db, report_id), user, now)


def _dedupe(values) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        text = value.strip() if isinstance(value, str) else ""
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def get_summary(
    db: Session,
    user: CurrentUser,
    *,
    from_date: date,
    to_date: date,
    department_id: int | None,
) -> DailyReportSummary:
    if from_date > to_date:
        raise AppError("INVALID_REQUEST", 400, "开始日期不能晚于结束日期")

    department = None
    if department_id is not None:
        department = repository.resolve_department_name(db, department_id)
        if department is None:
            raise AppError("INVALID_REQUEST", 400, "部门不存在")
        if user.role_code == "manager" and user.department != department:
            raise AppError("FORBIDDEN", 403, "只能查看本部门日报汇总",
                           {"required_role": "manager"})

    employee_filters = [
        repository.sys_user.c.user_type == "employee",
        repository.sys_user.c.status == "normal",
    ]
    if user.role_code == "manager":
        if user.department:
            employee_filters.append(repository.sys_user.c.department == user.department)
        else:
            employee_filters.append(repository.sys_user.c.id == user.id)
    elif department is not None:
        employee_filters.append(repository.sys_user.c.department == department)

    employees = (
        select(
            repository.sys_user.c.id.label("employee_id"),
            repository.sys_user.c.real_name,
        )
        .where(*employee_filters)
        .subquery()
    )
    employee_count = db.execute(select(func.count()).select_from(employees)).scalar_one()

    submitted_fields = [
        repository.employee_daily_report.c.employee_id.in_(
            select(employees.c.employee_id)
        ),
        repository.employee_daily_report.c.status == "submitted",
        repository.employee_daily_report.c.report_date >= from_date,
        repository.employee_daily_report.c.report_date <= to_date,
    ]
    submitted = (
        select(repository.employee_daily_report.c.employee_id)
        .where(*submitted_fields)
        .distinct()
        .subquery()
    )
    submitted_count = db.execute(select(func.count()).select_from(submitted)).scalar_one()

    pending_rows = db.execute(
        select(employees.c.employee_id, employees.c.real_name)
        .where(employees.c.employee_id.not_in(select(submitted.c.employee_id)))
        .order_by(employees.c.real_name, employees.c.employee_id)
    ).all()

    # 只取两列 JSON 供去重，不把日报正文拉进内存。
    aggregate_rows = db.execute(
        select(
            repository.employee_daily_report.c.key_progress,
            repository.employee_daily_report.c.risks,
        )
        .where(*submitted_fields)
        .order_by(repository.employee_daily_report.c.report_date,
                  repository.employee_daily_report.c.id)
    ).all()
    highlights = _dedupe(
        item for row in aggregate_rows for item in (row.key_progress or [])
    )
    risks = _dedupe(
        item for row in aggregate_rows for item in (row.risks or [])
    )[:_RISK_LIMIT]

    return DailyReportSummary(
        period_start=from_date,
        period_end=to_date,
        employee_count=employee_count,
        submitted_count=submitted_count,
        highlights=highlights,
        risks=risks,
        pending_employees=[
            PendingEmployee(employee_id=row.employee_id, real_name=row.real_name)
            for row in pending_rows
        ],
    )
