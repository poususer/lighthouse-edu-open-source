from datetime import datetime
from typing import Literal

from pydantic import BaseModel

TodoStatus = Literal["pending", "in_progress", "done", "cancelled"]
TodoType = Literal["leave_approval", "complaint_follow", "report_remind", "custom"]
TodoPriority = Literal["low", "medium", "high", "urgent"]


class TodoUpdateRequest(BaseModel):
    status: TodoStatus


class Todo(BaseModel):
    id: int
    assignee_id: int
    todo_type: TodoType
    title: str
    description: str | None = None
    related_type: str | None = None
    related_id: int | None = None
    priority: TodoPriority
    status: TodoStatus
    due_time: datetime | None = None


class TodoPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[Todo]
