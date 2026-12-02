from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

UserType = Literal["student", "employee", "admin"]
RoleCode = Literal["admin", "employee", "manager", "team_leader", "student"]
UserStatus = Literal["normal", "disabled"]
OrgLevel = Literal[1, 2, 3]
StudentStatus = Literal["active", "graduated", "suspended", "withdrawn"]


class User(BaseModel):
    id: int
    username: str
    real_name: str
    user_type: UserType
    role_code: RoleCode | None = None
    department: str | None = None
    contact_info: str | None = None
    status: UserStatus
    create_time: datetime | None = None


class UserPage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[User]


class StudentCreateRequest(BaseModel):
    student_no: str | None = Field(default=None, max_length=32)
    school: str | None = Field(default=None, max_length=128)
    major: str | None = Field(default=None, max_length=128)
    grade: str | None = Field(default=None, max_length=32)
    abroad_country: str | None = Field(default=None, max_length=64)
    class_teacher_id: int | None = None
    enroll_date: date | None = None
    status: StudentStatus = "active"


class UserCreateRequest(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,32}$")
    password: SecretStr = Field(min_length=8)
    real_name: str
    user_type: UserType
    role_code: RoleCode
    department: str | None = None
    contact_info: str | None = None
    student: StudentCreateRequest | None = None


class UserUpdateRequest(BaseModel):
    real_name: str | None = None
    role_code: RoleCode | None = None
    department: str | None = None
    contact_info: str | None = None
    status: UserStatus | None = None


class ResetPasswordRequest(BaseModel):
    password: SecretStr | None = Field(default=None, min_length=8)


class ResetPasswordResponse(BaseModel):
    temporary_password: str


class Organization(BaseModel):
    id: int
    org_name: str
    parent_id: int | None = None
    org_level: int
    manager_id: int | None = None
    sort_order: int
    status: int


class OrganizationCreateRequest(BaseModel):
    org_name: str
    org_level: OrgLevel
    parent_id: int | None = None
    manager_id: int | None = None
    sort_order: int = 0


class OrganizationUpdateRequest(BaseModel):
    org_name: str | None = None
    # 契约 §2 未列 parent_id；任务书要求可改父级并做环检测。
    parent_id: int | None = None
    manager_id: int | None = None
    sort_order: int | None = None
    status: Literal[0, 1] | None = None


class EmployeeBrief(BaseModel):
    id: int
    real_name: str
    contact_info: str | None = None


class OrganizationTreeNode(Organization):
    employees: list[EmployeeBrief] = Field(default_factory=list)
    children: list["OrganizationTreeNode"] = Field(default_factory=list)


OrganizationTreeNode.model_rebuild()
