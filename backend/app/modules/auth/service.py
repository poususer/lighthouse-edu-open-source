import logging
import re
import secrets

from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError
from app.core.security import ACCESS_TTL, CHAT_TTL, hash_password, issue_token, verify_password
from app.modules.auth import repository
from app.modules.auth.schemas import ChatTokenResponse, CurrentUser, TokenResponse

_ROLE_TYPES = {
    "admin": "admin", "student": "student",
    "employee": "employee", "manager": "employee", "team_leader": "employee",
}
_DUMMY_HASH = hash_password(secrets.token_hex(24))
_audit = logging.getLogger("uvicorn.error.auth")


def identity(row: RowMapping) -> CurrentUser:
    if _ROLE_TYPES.get(row["role_code"]) != row["user_type"]:
        raise AppError("UNAUTHORIZED", 401, "账号角色配置无效")
    return CurrentUser.model_validate(row)


def login(db: Session, username: str, password: str) -> TokenResponse:
    row = repository.by_username(db, username)
    matches = verify_password(password, row["password_hash"] if row else _DUMMY_HASH)
    if row is None or not matches:
        audit.set_login_attempt(username)
        audit.record_read("login_attempt", action="login")
        raise AppError("INVALID_CREDENTIALS", 401, "用户名或密码错误")
    if row["status"] != "normal":
        audit.set_login_attempt(username)
        audit.record_read("login_attempt", action="login")
        raise AppError("ACCOUNT_DISABLED", 403, "账号已停用，请联系管理员")
    user = identity(row)
    audit.set_login_attempt(username, user)
    audit.record_read("sys_user", user.id, action="login")
    return TokenResponse(access_token=issue_token(user.id, user.role_code, user.user_type),
                         expires_in=ACCESS_TTL, user=user)


def change_password(db: Session, user_id: int, old_password: str, new_password: str) -> None:
    row = repository.by_id(db, user_id)
    if not row or not verify_password(old_password, row["password_hash"]):
        raise AppError("INVALID_OLD_PASSWORD", 400, "原密码不正确")
    if not repository.replace_password(db, user_id, row["password_hash"], hash_password(new_password)):
        raise AppError("INVALID_OLD_PASSWORD", 400, "原密码已失效，请重试")
    audit.record_read("sys_user", user_id, action="change_password")


def current_user(db: Session, user: CurrentUser) -> CurrentUser:
    return user.model_copy(update={"contact_info": repository.contact_by_id(db, user.id)})


def update_contact(db: Session, user_id: int, value: str) -> CurrentUser:
    contact_info = re.sub(r"[\s-]", "", value.strip())
    if contact_info.startswith("+86"):
        contact_info = contact_info[3:]
    if not re.fullmatch(r"1[3-9]\d{9}", contact_info):
        raise AppError("INVALID_CONTACT", 400, "请输入有效的中国大陆手机号")
    if not repository.replace_contact(db, user_id, contact_info):
        raise AppError("ACCOUNT_UNAVAILABLE", 409, "账号当前不可用，请重新登录")
    audit.record_read("sys_user", user_id, action="update_contact")
    row = repository.by_id(db, user_id)
    if row is None:
        raise AppError("ACCOUNT_UNAVAILABLE", 409, "账号当前不可用，请重新登录")
    return current_user(db, identity(row))


def chat_token(user: CurrentUser) -> ChatTokenResponse:
    audit.record_read("chat_token", user.id, action="issue_token")
    return ChatTokenResponse(chat_token=issue_token(user.id, user.role_code, user.user_type, chat=True),
                             expires_in=CHAT_TTL)


def logout(user: CurrentUser) -> None:
    _audit.info('{"event":"logout","user_id":%d}', user.id)
