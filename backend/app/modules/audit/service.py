from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.audit import repository
from app.modules.audit.models import audit_log
from app.modules.audit.schemas import AuditChange, AuditLog, AuditLogPage

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")


def _local(value: datetime) -> datetime:
    return value.replace(tzinfo=_CST)


def _db_time(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(_CST).replace(tzinfo=None)


def list_logs(
    db: Session,
    *,
    actor_user_id: int | None,
    operation_id: str | None,
    action: str | None,
    object_type: str | None,
    object_id: str | None,
    result: str | None,
    start_time: datetime | None,
    end_time: datetime | None,
    page: int,
    page_size: int,
) -> AuditLogPage:
    conditions = []
    if actor_user_id is not None:
        conditions.append(audit_log.c.actor_user_id == actor_user_id)
    if operation_id:
        conditions.append(audit_log.c.operation_id == operation_id)
    if action:
        conditions.append(audit_log.c.action == action)
    if object_type:
        conditions.append(audit_log.c.object_type == object_type)
    if object_id:
        conditions.append(audit_log.c.object_id == object_id)
    if result:
        conditions.append(audit_log.c.result == result)
    start = _db_time(start_time)
    end = _db_time(end_time)
    if start is not None and end is not None and start > end:
        raise AppError("INVALID_REQUEST", 400, "开始时间不能晚于结束时间")
    if start is not None:
        conditions.append(audit_log.c.create_time >= start)
    if end is not None:
        conditions.append(audit_log.c.create_time <= end)

    total = repository.count_logs(db, conditions)
    rows = repository.list_logs(db, conditions, (page - 1) * page_size, page_size)
    ids = [int(row["id"]) for row in rows]
    changes_by_id: dict[int, list[AuditChange]] = {}
    for row in repository.list_changes(db, ids):
        changes_by_id.setdefault(int(row["audit_id"]), []).append(
            AuditChange(
                object_type=row["object_type"],
                object_id=row["object_id"],
                row_action=row["row_action"],
                field_name=row["field_name"],
                old_value=row["old_value"],
                new_value=row["new_value"],
                value_redacted=bool(row["value_redacted"]),
            )
        )

    items = []
    for row in rows:
        data = dict(row)
        data["create_time"] = _local(data["create_time"])
        data["changes"] = changes_by_id.get(int(row["id"]), [])
        items.append(AuditLog.model_validate(data))
    return AuditLogPage(page=page, page_size=page_size, total=total, items=items)
