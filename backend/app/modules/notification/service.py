from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core import sorting
from app.core.errors import AppError
from app.db.session import get_engine
from app.modules.auth.schemas import CurrentUser
from app.modules.notification import repository
from app.modules.notification.schemas import Notification, NotificationPage

LEAVE_DECIDED = "leave_decided"
TICKET_UPDATED = "ticket_updated"
TICKET_RESOLVED = "ticket_resolved"
TICKET_ASSIGNED = "ticket_assigned"
TICKET_UNASSIGNED = "ticket_unassigned"
PSYCH_ALERT = "psych_alert"
STUDENT_TRANSFERRED = "student_transferred"
REPORT_REMINDER = "report_reminder"
REPORT_REVISED = "report_revised"

TITLE_MAX_LENGTH = 255
_SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _local(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=_SHANGHAI) if value.tzinfo is None else value


def _to_notification(row) -> Notification:
    return Notification(
        id=row["id"],
        notification_type=row["notification_type"],
        title=row["title"],
        content=row["content"],
        related_type=row["related_type"],
        related_id=row["related_id"],
        channel=row["channel"],
        status=row["status"],
        read_time=_local(row["read_time"]),
        create_time=_local(row["create_time"]),
    )


def notify(
    user_id: int,
    notification_type: str,
    title: str,
    content: str,
    related_type: str | None = None,
    related_id: int | None = None,
    *, db: Session | None = None,
) -> int:
    """Write one system notification and return its id.

    Other modules import this function and the type constants above; they must
    not build notification rows themselves.
    """
    if len(title) > TITLE_MAX_LENGTH:
        raise AppError("INVALID_REQUEST", 400, "通知标题不能超过 255 字")
    if not content or not content.strip():
        raise AppError("INVALID_REQUEST", 400, "通知内容不能为空")

    values = dict(user_id=user_id, notification_type=notification_type, title=title,
                  content=content, related_type=related_type, related_id=related_id, now=_now())
    if db is not None:
        return repository.insert_notification(db, **values)
    with Session(get_engine()) as session, session.begin():
        return repository.insert_notification(session, **values)


def list_notifications(
    db: Session,
    user: CurrentUser,
    *,
    unread_only: bool,
    page: int,
    page_size: int,
    sort: str | None = None,
) -> NotificationPage:
    total = repository.count_for_user(db, user.id, unread_only=unread_only)
    order = sorting.parse_sort(sort, ("create_time",))
    rows = repository.list_for_user(
        db,
        user.id,
        unread_only=unread_only,
        offset=(page - 1) * page_size,
        limit=page_size,
        sort=order,
    )
    return NotificationPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[_to_notification(row) for row in rows],
    )


def read_notification(db: Session, user: CurrentUser, notification_id: int) -> Notification:
    row = repository.get_by_id(db, notification_id)
    if row is None:
        raise AppError("NOT_FOUND", 404, "通知不存在")
    if int(row["user_id"]) != user.id:
        raise AppError("FORBIDDEN", 403, "无权访问该通知")
    if row["read_time"] is None:
        repository.mark_read(db, notification_id, _now())
        db.commit()
        row = repository.get_by_id(db, notification_id)
    return _to_notification(row)
