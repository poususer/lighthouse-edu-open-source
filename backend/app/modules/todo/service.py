from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core import sorting
from app.core.errors import AppError
from app.db.session import get_engine
from app.modules.auth.schemas import CurrentUser
from app.modules.todo import repository
from app.modules.todo.schemas import (
    Todo,
    TodoPage,
    TodoPriority,
    TodoStatus,
    TodoType,
    TodoUpdateRequest,
)

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")
_TODO_TYPES = {"leave_approval", "complaint_follow", "report_remind", "custom"}
_PRIORITIES = {"low", "medium", "high", "urgent"}
_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"in_progress", "cancelled"},
    "in_progress": {"done", "cancelled"},
    "done": set(),
    "cancelled": set(),
}


def _now() -> datetime:
    return datetime.now(_CST).replace(tzinfo=None)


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


def _todo_out(row) -> Todo:
    data = dict(row)
    data["due_time"] = _to_cst(data["due_time"])
    return Todo.model_validate(data)


def list_todos(
    db: Session,
    user: CurrentUser,
    *,
    status: TodoStatus | None,
    todo_type: TodoType | None,
    page: int,
    page_size: int,
    pending_first: bool = False,
    sort: str | None = None,
) -> TodoPage:
    conditions = []
    if status is not None:
        conditions.append(repository.todo_item.c.status == status)
    if todo_type is not None:
        conditions.append(repository.todo_item.c.todo_type == todo_type)

    total = repository.count_for_user(db, user.id, conditions)
    order = sorting.parse_sort(sort, ("create_time", "due_time", "priority"))
    rows = repository.list_for_user(
        db, user.id, conditions, (page - 1) * page_size, page_size,
        pending_first=pending_first, sort=order,
    )
    return TodoPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[_todo_out(row) for row in rows],
    )


def update_todo(
    db: Session, user: CurrentUser, todo_id: int, body: TodoUpdateRequest,
) -> Todo:
    row = repository.get_todo(db, todo_id, lock=True)
    if row is None:
        raise AppError("NOT_FOUND", 404, "待办不存在")
    if row["assignee_id"] != user.id:
        raise AppError("FORBIDDEN", 403, "只能操作自己的待办",
                       {"required_role": "self"})

    target = body.status
    if target != row["status"]:
        if target not in _TRANSITIONS.get(row["status"], set()):
            raise AppError(
                "INVALID_STATUS_TRANSITION",
                400,
                f"不允许从 {row['status']} 流转到 {target}",
                {"from": row["status"], "to": target},
            )
        now = _now()
        repository.update_todo(db, todo_id, {
            "status": target,
            "completed_time": now if target == "done" else None,
            "update_time": now,
        })
        db.commit()
        row = repository.get_todo(db, todo_id)
    return _todo_out(row)


def create_todo(
    assignee_id: int,
    todo_type: str,
    title: str,
    description: str | None = None,
    related_type: str | None = None,
    related_id: int | None = None,
    priority: str = "medium",
    due_time: datetime | None = None,
    *, db: Session | None = None,
) -> int:
    """供 M06/M07/M08 调用的唯一待办写入入口，其他模块不得直接插 todo_item。"""
    if todo_type not in _TODO_TYPES:
        raise AppError("INVALID_REQUEST", 400, "无效的待办类型")
    if priority not in _PRIORITIES:
        raise AppError("INVALID_REQUEST", 400, "无效的优先级")
    if not title or not title.strip():
        raise AppError("INVALID_REQUEST", 400, "待办标题不能为空")
    if len(title) > 255:
        raise AppError("INVALID_REQUEST", 400, "待办标题不能超过 255 字")

    now = _now()
    values = {
        "assignee_id": assignee_id,
        "todo_type": todo_type,
        "title": title.strip(),
        "description": description,
        "related_type": related_type,
        "related_id": related_id,
        "priority": priority,
        "status": "pending",
        "due_time": _to_db_time(due_time),
        "completed_time": None,
        "create_time": now,
        "update_time": now,
    }
    if db is not None:
        return repository.insert_todo(db, values)
    with Session(get_engine()) as session, session.begin():
        return repository.insert_todo(session, values)


def complete_related(db: Session, related_type: str, related_id: int) -> None:
    """The authorized business action owns the transaction and completes its open tasks."""
    repository.complete_related(db, related_type, related_id, _now())


def reassign_related(db: Session, related_type: str, related_id: int, assignee_id: int) -> int:
    """Move one related record's open todos to a new assignee, keeping exactly one."""
    rows = repository.open_related(db, related_type, related_id)
    if not rows:
        return 0
    now = _now()
    for extra in rows[1:]:
        repository.update_todo(db, extra["id"], {"status": "cancelled", "update_time": now})
    if rows[0]["assignee_id"] != assignee_id:
        repository.update_todo(db, rows[0]["id"], {"assignee_id": assignee_id, "update_time": now})
    return 1
