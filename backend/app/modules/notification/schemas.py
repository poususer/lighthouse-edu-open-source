from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Notification(BaseModel):
    id: int
    notification_type: str
    title: str
    content: str
    related_type: str | None = None
    related_id: int | None = None
    channel: Literal["system", "email", "sms", "wechat"]
    status: Literal["pending", "sent", "failed"]
    read_time: datetime | None = None
    create_time: datetime


class NotificationPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[Notification]
