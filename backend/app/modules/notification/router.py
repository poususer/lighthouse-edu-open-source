from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.notification import service
from app.modules.notification.schemas import Notification, NotificationPage

router = APIRouter(
    prefix="/api/v1/notifications", tags=["Todo"], route_class=ContractRoute,
)
Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@router.get("", operation_id="listNotifications", response_model=NotificationPage)
def list_notifications(
    db: Database,
    user: Authenticated,
    unread_only: bool = False,
    sort: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
) -> NotificationPage:
    return service.list_notifications(
        db, user, unread_only=unread_only, sort=sort, page=page, page_size=page_size,
    )


@router.patch("/{notification_id}/read", operation_id="readNotification", response_model=Notification)
def read_notification(notification_id: int, db: Database, user: Authenticated) -> Notification:
    return service.read_notification(db, user, notification_id)
