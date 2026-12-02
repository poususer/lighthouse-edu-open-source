from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    and_,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Session

from app.core import audit

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

# 用户列表走 uk_username / idx_user_type；关键词为包含匹配，无可用索引。
sys_user = Table(
    "sys_user",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("username", String(64)),
    Column("password_hash", String(255)),
    Column("real_name", String(64)),
    Column("user_type", String(16)),
    Column("role_id", BigInteger),
    Column("department", String(128)),
    Column("contact_info", String(128)),
    Column("status", String(16)),
    Column("must_change_password", Integer),
    Column("create_time", DateTime),
)

sys_role = Table(
    "sys_role",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("role_code", String(32)),
    Column("status", Integer),
)

# 平铺列表与树按 sort_order 排序；父子关系走 PRIMARY / idx_parent_id。
sys_organization = Table(
    "sys_organization",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("org_name", String(128)),
    Column("parent_id", BigInteger),
    Column("org_level", Integer),
    Column("manager_id", BigInteger),
    Column("sort_order", Integer),
    Column("status", Integer),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)

_USER_COLUMNS = (
    sys_user.c.id,
    sys_user.c.username,
    sys_user.c.real_name,
    sys_user.c.user_type,
    sys_user.c.department,
    sys_user.c.contact_info,
    sys_user.c.status,
    sys_user.c.create_time,
    sys_role.c.role_code,
)


def _user_select():
    return (
        select(*_USER_COLUMNS)
        .select_from(sys_user.outerjoin(sys_role, sys_user.c.role_id == sys_role.c.id))
    )


_USER_SORT = {
    "create_time": sys_user.c.create_time,
    "username": sys_user.c.username,
    "real_name": sys_user.c.real_name,
}


def count_users(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(sys_user).where(*conditions)
    return db.execute(stmt).scalar_one()


def list_users(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    col = _USER_SORT[sort[0]] if sort else sys_user.c.create_time
    desc = sort[1] if sort else True
    stmt = (_user_select().where(*conditions)
            .order_by(col.desc() if desc else col.asc(), sys_user.c.id.desc())
            .offset(offset).limit(limit))
    return db.execute(stmt).mappings().all()


def get_user(db: Session, user_id: int):
    return db.execute(_user_select().where(sys_user.c.id == user_id)).mappings().one_or_none()


def username_exists(db: Session, username: str) -> bool:
    stmt = select(sys_user.c.id).where(sys_user.c.username == username).limit(1)
    return db.execute(stmt).first() is not None


def role_by_code(db: Session, role_code: str):
    stmt = select(sys_role.c.id, sys_role.c.status).where(sys_role.c.role_code == role_code)
    return db.execute(stmt).mappings().one_or_none()


def insert_user(db: Session, values: dict) -> int:
    result = audit.insert_row(db, sys_user, values)
    return int(result.inserted_primary_key[0])


def update_user(db: Session, user_id: int, values: dict) -> None:
    audit.update_rows(db, sys_user, sys_user.c.id == user_id, values)


def replace_password(db: Session, user_id: int, password_hash: str) -> None:
    audit.update_rows(
        db, sys_user, sys_user.c.id == user_id, {"password_hash": password_hash}
    )


def unassigned_department_condition():
    """在职员工，部门为空或名称不在任何组织里。"""
    in_org = select(sys_organization.c.id).where(
        sys_organization.c.org_name == sys_user.c.department
    ).exists()
    return and_(
        sys_user.c.user_type == "employee",
        sys_user.c.status == "normal",
        or_(
            sys_user.c.department.is_(None),
            func.trim(sys_user.c.department) == "",
            ~in_org,
        ),
    )


def organization_name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    """去首尾空格、忽略大小写比较组织名。"""
    stmt = select(sys_organization.c.id).where(
        func.lower(func.trim(sys_organization.c.org_name)) == name.strip().lower()
    )
    if exclude_id is not None:
        stmt = stmt.where(sys_organization.c.id != exclude_id)
    return db.execute(stmt.limit(1)).first() is not None


def active_organization_exists(db: Session, name: str) -> bool:
    stmt = select(sys_organization.c.id).where(
        sys_organization.c.org_name == name, sys_organization.c.status == 1
    ).limit(1)
    return db.execute(stmt).first() is not None


def count_active_employees_in_department(db: Session, org_name: str) -> int:
    stmt = select(func.count()).select_from(sys_user).where(
        sys_user.c.user_type == "employee",
        sys_user.c.status == "normal",
        sys_user.c.department == org_name,
    )
    return db.execute(stmt).scalar_one()


def list_organizations(db: Session):
    stmt = select(sys_organization).order_by(
        sys_organization.c.sort_order, sys_organization.c.id)
    return db.execute(stmt).mappings().all()


def lock_hierarchy(db: Session):
    return db.execute(select(sys_organization).order_by(sys_organization.c.id)
                      .with_for_update()).mappings().all()


def get_organization(db: Session, org_id: int):
    stmt = select(sys_organization).where(sys_organization.c.id == org_id)
    return db.execute(stmt).mappings().one_or_none()


def insert_organization(db: Session, values: dict) -> int:
    result = audit.insert_row(db, sys_organization, values)
    return int(result.inserted_primary_key[0])


def update_organization(db: Session, org_id: int, values: dict) -> None:
    audit.update_rows(
        db, sys_organization, sys_organization.c.id == org_id, values
    )


def update_employee_departments(db: Session, old_name: str, new_name: str) -> None:
    audit.update_rows(
        db,
        sys_user,
        (sys_user.c.user_type == "employee") & (sys_user.c.department == old_name),
        {"department": new_name},
    )


def list_employees(db: Session):
    stmt = select(
        sys_user.c.id, sys_user.c.real_name, sys_user.c.contact_info, sys_user.c.department,
    ).where(
        sys_user.c.user_type == "employee",
        sys_user.c.status == "normal",
        sys_user.c.department.is_not(None),
    ).order_by(sys_user.c.id)
    return db.execute(stmt).mappings().all()
