import hmac
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.modules.auth import repository as auth_repository
from app.modules.auth import service as auth_service
from app.modules.auth.schemas import CurrentUser

Database = Annotated[Session, Depends(get_db)]


def require_agent(
    db: Database,
    x_service_token: str = Header(default="", alias="X-Service-Token"),
    x_acting_user_id: int = Header(alias="X-Acting-User-Id"),
) -> CurrentUser:
    expected = get_settings().ai_service_token
    if not expected or not hmac.compare_digest(x_service_token, expected):
        raise AppError("UNAUTHORIZED", 401, "服务令牌无效")
    row = auth_repository.by_id(db, x_acting_user_id)
    if row is None or row["status"] != "normal":
        raise AppError("UNAUTHORIZED", 401, "操作人不存在或已停用")
    user = auth_service.identity(row)
    audit.set_actor(user, "ai")
    return user
