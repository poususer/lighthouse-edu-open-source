from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

TicketType = Literal["complaint", "suggestion", "consult"]
TicketStatus = Literal["pending", "processing", "resolved", "closed"]
TicketPriority = Literal["low", "medium", "high", "urgent"]


class FeedbackCreateRequest(BaseModel):
    ticket_type: TicketType
    category: str | None = Field(default=None, max_length=64)
    title: str | None = Field(default=None, max_length=255)
    content: str = Field(max_length=2000)
    detail: str | None = None


class FeedbackUpdateRequest(BaseModel):
    status: Literal["processing", "resolved", "closed"] | None = None
    priority: TicketPriority | None = None
    assignee_id: int | None = None


class FeedbackResolveRequest(BaseModel):
    solution: str
    notify: bool = True


class SatisfactionRequest(BaseModel):
    satisfaction: int = Field(ge=1, le=5)


class FeedbackTicket(BaseModel):
    id: int
    student_id: int
    ticket_type: TicketType
    category: str | None = None
    title: str | None = None
    content: str
    detail: str | None = None
    status: TicketStatus
    priority: TicketPriority
    assignee_id: int | None = None
    solution: str | None = None
    satisfaction: int | None = None
    create_time: datetime


class FeedbackTicketPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[FeedbackTicket]
