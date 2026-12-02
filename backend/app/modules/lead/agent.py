from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError
from app.db.session import get_db
from app.modules.auth import repository, service
from app.modules.auth.schemas import CurrentUser
from app.modules.chat.router import require_service_token


def optional_actor(
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[None, Depends(require_service_token)],
    acting_id: Annotated[str | None, Header(alias="X-Acting-User-Id")] = None,
) -> CurrentUser | None:
    if acting_id is None:
        audit.set_visitor()
        return None
    if not acting_id.isascii() or not acting_id.isdigit() or len(acting_id) > 19:
        raise AppError("UNAUTHORIZED", 401, "操作人无效")
    user_id = int(acting_id)
    row = repository.by_id(db, user_id) if 0 < user_id < 2**63 else None
    if row is None or row["status"] != "normal":
        raise AppError("UNAUTHORIZED", 401, "操作人不存在或已停用")
    user = service.identity(row)
    audit.set_actor(user, "ai")
    return user


OptionalActor = Annotated[CurrentUser | None, Depends(optional_actor)]


def required_actor(actor: OptionalActor) -> CurrentUser:
    if actor is None:
        raise AppError("UNAUTHORIZED", 401, "缺少操作人")
    return actor


RequiredActor = Annotated[CurrentUser, Depends(required_actor)]


def staff_actor(actor: RequiredActor) -> CurrentUser:
    if actor.role_code == "student":
        raise AppError("FORBIDDEN", 403, "此操作需要员工身份")
    return actor


StaffActor = Annotated[CurrentUser, Depends(staff_actor)]
