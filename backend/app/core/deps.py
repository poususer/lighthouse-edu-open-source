from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.modules.auth import repository, service
from app.modules.auth.schemas import CurrentUser, RoleCode

_bearer = HTTPBearer(auto_error=False, scheme_name="bearerAuth")
_ROLE_NAMES = {
    "admin": "管理员", "employee": "员工", "manager": "经理",
    "team_leader": "班主任", "student": "学生",
}
# 首次登录改密被要求时，只放行查看身份、改密和退出。
_PASSWORD_CHANGE_PATHS = {
    "/api/v1/auth/me",
    "/api/v1/auth/change-password",
    "/api/v1/auth/logout",
}


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> CurrentUser:
    if credentials is None:
        raise AppError("UNAUTHORIZED", 401, "请先登录")
    claims = decode_access_token(credentials.credentials)
    row = repository.by_id(db, int(claims["sub"]))
    if row is None or row["status"] != "normal":
        raise AppError("UNAUTHORIZED", 401, "账号已失效，请重新登录")
    user = service.identity(row)
    if (claims["role"], claims["type"]) != (user.role_code, user.user_type):
        raise AppError("UNAUTHORIZED", 401, "账号权限已变更，请重新登录")
    if user.must_change_password and request.url.path not in _PASSWORD_CHANGE_PATHS:
        raise AppError("PASSWORD_CHANGE_REQUIRED", 403, "首次登录请先修改密码")
    audit.set_actor(user)
    return user


def require_roles(*codes: RoleCode):
    if not codes or any(code not in _ROLE_NAMES for code in codes):
        raise ValueError("An explicit list of valid role codes is required")

    def check(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if user.role_code not in codes:
            names = "、".join(_ROLE_NAMES[code] for code in codes)
            required = codes[0] if len(codes) == 1 else list(codes)
            raise AppError("FORBIDDEN", 403, f"该操作仅限{names}", {"required_role": required})
        return user

    return check


require_admin = require_roles("admin")
