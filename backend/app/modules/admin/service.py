import secrets
import string
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit, sorting
from app.core.errors import AppError
from app.core.security import hash_password
from app.modules.lead.service import release_disabled_owner
from app.modules.lead.repository import lock_owner
from app.modules.admin import repository
from app.modules.student_service import repository as student_repository
from app.modules.admin.schemas import (
    EmployeeBrief,
    Organization,
    OrganizationCreateRequest,
    OrganizationTreeNode,
    OrganizationUpdateRequest,
    ResetPasswordRequest,
    ResetPasswordResponse,
    User,
    UserCreateRequest,
    UserPage,
    UserUpdateRequest,
)
from app.modules.auth.schemas import CurrentUser

_CST = timezone(timedelta(hours=8))
_ROLE_USER_TYPES = {
    "student": "student",
    "admin": "admin",
    "employee": "employee",
    "manager": "employee",
    "team_leader": "employee",
}
_PASSWORD_ALPHABET = string.ascii_letters + string.digits


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _local(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=_CST) if value.tzinfo is None else value.astimezone(_CST)


def _user_out(row) -> User:
    data = dict(row)
    data["create_time"] = _local(data.get("create_time"))
    return User.model_validate(data)


def _user_not_found() -> AppError:
    return AppError("USER_NOT_FOUND", 404, "用户不存在")


def _org_not_found() -> AppError:
    return AppError("ORG_NOT_FOUND", 404, "组织不存在")


def _role_id(db: Session, role_code: str, user_type: str) -> int:
    if _ROLE_USER_TYPES[role_code] != user_type:
        raise AppError("ROLE_TYPE_MISMATCH", 400, "角色与用户类型不匹配",
                       {"role_code": role_code, "user_type": user_type})
    role = repository.role_by_code(db, role_code)
    if role is None or role["status"] != 1:
        raise AppError("INVALID_REQUEST", 400, "角色不存在或已停用", {"role_code": role_code})
    return int(role["id"])


def list_users(
    db: Session,
    *,
    user_type: str | None,
    keyword: str | None,
    status: str | None,
    page: int,
    page_size: int,
    sort: str | None = None,
    unassigned: bool = False,
) -> UserPage:
    conditions = []
    if user_type is not None:
        conditions.append(repository.sys_user.c.user_type == user_type)
    if status is not None:
        conditions.append(repository.sys_user.c.status == status)
    if unassigned:
        conditions.append(repository.unassigned_department_condition())
    if keyword:
        like = f"%{keyword}%"
        conditions.append(or_(repository.sys_user.c.username.like(like),
                              repository.sys_user.c.real_name.like(like)))
    total = repository.count_users(db, conditions)
    order = sorting.parse_sort(sort, ("create_time", "username", "real_name"))
    rows = repository.list_users(db, conditions, (page - 1) * page_size, page_size,
                                 sort=order)
    return UserPage(page=page, page_size=page_size, total=total,
                    items=[_user_out(row) for row in rows])


def _department_value(db: Session, user_type: str, department: str | None) -> str | None:
    """员工部门只能取启用中的组织名；学生的院系、管理员不校验。"""
    if user_type != "employee" or department is None:
        return department
    name = department.strip()
    if not name:
        return None
    if not repository.active_organization_exists(db, name):
        raise AppError("INVALID_REQUEST", 400, "部门不存在或已停用", {"department": name})
    return name


def create_user(db: Session, body: UserCreateRequest) -> User:
    role_id = _role_id(db, body.role_code, body.user_type)
    if repository.username_exists(db, body.username):
        raise AppError("USERNAME_TAKEN", 409, "用户名已存在", {"username": body.username})
    department = _department_value(db, body.user_type, body.department)
    if body.user_type == "student" and body.student is None:
        raise AppError("INVALID_REQUEST", 400, "学生账号需要同时填写学籍信息")
    if body.user_type != "student" and body.student is not None:
        raise AppError("INVALID_REQUEST", 400, "只有学生账号可以填写学籍信息")
    if body.student and body.student.class_teacher_id is not None:
        teacher = lock_owner(db, body.student.class_teacher_id)
        if teacher is None or teacher["user_type"] != "employee" or teacher["status"] != "normal":
            raise AppError("INVALID_REQUEST", 400, "班主任必须是状态正常的员工")

    now = _now()
    values = {
        "username": body.username,
        "password_hash": hash_password(body.password.get_secret_value()),
        "real_name": body.real_name,
        "user_type": body.user_type,
        "role_id": role_id,
        "department": department,
        "contact_info": body.contact_info,
        "status": "normal",
        "must_change_password": 1 if body.user_type == "student" else 0,
        "create_time": now,
    }
    try:
        user_id = repository.insert_user(db, values)
        if body.student is not None:
            student = body.student
            audit.insert_row(db, student_repository.student_info, {
                "user_id": user_id,
                "student_no": student.student_no,
                "school": student.school,
                "major": student.major,
                "grade": student.grade,
                "abroad_country": student.abroad_country,
                "class_teacher_id": student.class_teacher_id,
                "enroll_date": student.enroll_date,
                "status": student.status,
                "create_time": now,
                "update_time": now,
            })
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError("USERNAME_TAKEN", 409, "用户名已存在",
                       {"username": body.username}) from None
    return _user_out(repository.get_user(db, user_id))


def update_user(db: Session, current: CurrentUser, user_id: int,
                body: UserUpdateRequest) -> User:
    row = repository.get_user(db, user_id)
    if row is None:
        raise _user_not_found()

    values = body.model_dump(exclude_unset=True)
    for field in ("real_name", "role_code", "status"):
        if field in values and values[field] is None:
            raise AppError("INVALID_REQUEST", 400, "字段不能为空", {"field": field})
    if "department" in values:
        values["department"] = _department_value(db, row["user_type"], values["department"])

    if user_id == current.id:
        locks_out = values.get("status") == "disabled"
        if "role_code" in values and values["role_code"] != "admin":
            locks_out = True
        if locks_out:
            raise AppError("SELF_LOCKOUT", 400, "不能停用自己或取消自己的管理员角色")

    if "role_code" in values:
        values["role_id"] = _role_id(db, values.pop("role_code"), row["user_type"])

    if not values:
        return _user_out(row)
    repository.update_user(db, user_id, values)
    if values.get("status") == "disabled":
        release_disabled_owner(db, user_id)
    db.commit()
    return _user_out(repository.get_user(db, user_id))


def reset_password(db: Session, user_id: int,
                   body: ResetPasswordRequest | None) -> ResetPasswordResponse:
    if repository.get_user(db, user_id) is None:
        raise _user_not_found()
    if body is not None and body.password is not None:
        password = body.password.get_secret_value()
    else:
        password = "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(12))
    repository.replace_password(db, user_id, hash_password(password))
    db.commit()
    audit.record_read("sys_user", user_id, action="reset_password")
    return ResetPasswordResponse(temporary_password=password)


def _org_fields(row) -> dict:
    return {
        "id": int(row["id"]),
        "org_name": row["org_name"],
        "parent_id": int(row["parent_id"]) if row["parent_id"] is not None else None,
        "org_level": int(row["org_level"]),
        "manager_id": int(row["manager_id"]) if row["manager_id"] is not None else None,
        "sort_order": int(row["sort_order"]),
        "status": int(row["status"]),
    }


def _org_out(row) -> Organization:
    return Organization.model_validate(_org_fields(row))


def list_organizations(db: Session) -> list[Organization]:
    return [_org_out(row) for row in repository.list_organizations(db)]


def create_organization(db: Session, body: OrganizationCreateRequest) -> Organization:
    org_name = body.org_name.strip()
    if repository.organization_name_taken(db, org_name):
        raise AppError("ORG_NAME_TAKEN", 409, "组织名称已存在", {"org_name": org_name})
    level = 1
    if body.parent_id is not None:
        rows = repository.lock_hierarchy(db)
        parent = next((r for r in rows if r["id"] == body.parent_id), None)
        if parent is None or parent["status"] != 1:
            raise AppError("INVALID_REQUEST", 400, "父级组织不存在或已停用")
        level = int(parent["org_level"]) + 1
        if level > 3:
            raise AppError("INVALID_REQUEST", 400, "组织层级不能超过 3 级")
    if body.org_level != level:
        raise AppError("INVALID_REQUEST", 400, "组织层级必须等于父级层级 + 1",
                       {"expected": level})

    now = _now()
    org_id = repository.insert_organization(db, {
        "org_name": org_name,
        "parent_id": body.parent_id,
        "org_level": level,
        "manager_id": body.manager_id,
        "sort_order": body.sort_order,
        "status": 1,
        "create_time": now,
        "update_time": now,
    })
    db.commit()
    return _org_out(repository.get_organization(db, org_id))


def update_organization(db: Session, org_id: int,
                        body: OrganizationUpdateRequest) -> Organization:
    values = body.model_dump(exclude_unset=True)
    if "parent_id" in values:
        nodes = {r['id']: r for r in repository.lock_hierarchy(db)}
        row = nodes.get(org_id)
    else:
        row = repository.get_organization(db, org_id)
    if row is None:
        raise _org_not_found()
    for field in ('org_name', 'sort_order', 'status'):
        if field in values and values[field] is None:
            raise AppError("INVALID_REQUEST", 400, "字段不能为空", {"field": field})

    if "org_name" in values:
        values["org_name"] = values["org_name"].strip()
        if (values["org_name"] != row["org_name"]
                and repository.organization_name_taken(db, values["org_name"],
                                                       exclude_id=org_id)):
            raise AppError("ORG_NAME_TAKEN", 409, "组织名称已存在",
                           {"org_name": values["org_name"]})

    if values.get("status") == 0 and int(row["status"]) == 1:
        # 改名与停用同批提交时，成员会先被级联到新名称，新旧名称都要统计。
        count = repository.count_active_employees_in_department(db, row["org_name"])
        target_name = values.get("org_name", row["org_name"])
        if target_name != row["org_name"]:
            count += repository.count_active_employees_in_department(db, target_name)
        if count:
            raise AppError("ORG_HAS_EMPLOYEES", 400,
                           f"还有 {count} 名员工隶属该组织，请先调整部门",
                           {"employee_count": count})

    if "parent_id" in values:
        parent_id = values['parent_id']
        level = 1
        if parent_id is not None:
            parent = nodes.get(parent_id)
            if parent is None or not parent['status']:
                raise AppError("INVALID_REQUEST", 400, "父级组织不存在或已停用")
            level = parent['org_level'] + 1
        children = {}
        for node in nodes.values():
            children.setdefault(node['parent_id'], []).append(node['id'])
        pending = [(org_id, level)]
        levels = {}
        while pending:
            node_id, depth = pending.pop()
            if node_id == parent_id or node_id in levels:
                raise AppError("INVALID_REQUEST", 400, "组织父级不能是自己或自己的后代")
            if depth > 3:
                raise AppError("INVALID_REQUEST", 400, "组织层级不能超过 3 级")
            levels[node_id] = depth
            pending.extend((child, depth + 1) for child in children.get(node_id, []))
        values['org_level'] = levels.pop(org_id)
        for child, depth in levels.items():
            if nodes[child]['org_level'] != depth:
                repository.update_organization(db, child, {'org_level': depth, 'update_time': _now()})

    if not values:
        return _org_out(row)
    if "org_name" in values and values["org_name"] != row["org_name"]:
        repository.update_employee_departments(db, row["org_name"], values["org_name"])
    values["update_time"] = _now()
    repository.update_organization(db, org_id, values)
    db.commit()
    return _org_out(repository.get_organization(db, org_id))


def org_tree(db: Session) -> list[OrganizationTreeNode]:
    rows = repository.list_organizations(db)
    employees: dict[str, list[EmployeeBrief]] = {}
    for item in repository.list_employees(db):
        employees.setdefault(item["department"], []).append(
            EmployeeBrief(id=int(item["id"]), real_name=item["real_name"],
                          contact_info=item["contact_info"])
        )

    nodes: dict[int, OrganizationTreeNode] = {}
    for row in rows:
        node = OrganizationTreeNode(**_org_fields(row),
                                    employees=employees.get(row["org_name"], []))
        nodes[node.id] = node

    roots: list[OrganizationTreeNode] = []
    for row in rows:
        node = nodes[int(row["id"])]
        parent_id = row["parent_id"]
        if parent_id is not None and int(parent_id) in nodes:
            nodes[int(parent_id)].children.append(node)
        else:
            roots.append(node)

    def _sort(items: list[OrganizationTreeNode]) -> None:
        items.sort(key=lambda item: (item.sort_order, item.id))
        for item in items:
            _sort(item.children)

    _sort(roots)
    return roots
