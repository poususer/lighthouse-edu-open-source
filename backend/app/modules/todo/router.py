from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.lead.agent import RequiredActor
from app.modules.todo import service
from app.modules.todo.schemas import (
    Todo,
    TodoPage,
    TodoType,
    TodoUpdateRequest,
    TodoStatus,
)

router = APIRouter()
public = APIRouter(prefix="/api/v1/todos", tags=["Todo"], route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@public.get("", operation_id="listTodos", response_model=TodoPage,
            response_model_exclude_none=True)
def list_todos(
    db: Database,
    user: Authenticated,
    status: TodoStatus | None = None,
    todo_type: TodoType | None = None,
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> TodoPage:
    return service.list_todos(
        db, user, status=status, todo_type=todo_type, sort=sort,
        page=page, page_size=page_size,
    )


@public.patch("/{todo_id}", operation_id="updateTodo", response_model=Todo,
              response_model_exclude_none=True)
def update_todo(
    todo_id: int, body: TodoUpdateRequest, db: Database, user: Authenticated,
) -> Todo:
    return service.update_todo(db, user, todo_id, body)


internal = APIRouter(prefix="/api/v1/internal/ai", tags=["Internal"], route_class=ContractRoute)


@internal.get("/todos", operation_id="aiListTodos", response_model=TodoPage,
              response_model_exclude_none=True)
def ai_list_todos(db: Database, actor: RequiredActor) -> TodoPage:
    return service.list_todos(
        db, actor, status=None, todo_type=None, page=1, page_size=50, pending_first=True,
    )


router.include_router(public)
router.include_router(internal)
