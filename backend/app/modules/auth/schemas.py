from typing import Literal

from pydantic import BaseModel, Field, SecretStr

RoleCode = Literal["admin", "employee", "manager", "team_leader", "student"]
UserType = Literal["student", "employee", "admin"]


class LoginRequest(BaseModel):
    username: str
    password: SecretStr


class ChangePasswordRequest(BaseModel):
    old_password: SecretStr
    new_password: SecretStr = Field(min_length=8)


class ContactUpdateRequest(BaseModel):
    contact_info: str = Field(max_length=32)


class CurrentUser(BaseModel):
    id: int
    username: str
    real_name: str
    user_type: UserType
    role_code: RoleCode
    department: str | None = None
    contact_info: str | None = None
    student_id: int | None = None
    must_change_password: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: CurrentUser


class ChatTokenResponse(BaseModel):
    chat_token: str
    expires_in: int
