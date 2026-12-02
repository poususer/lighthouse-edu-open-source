from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    func,
    select,
)
from sqlalchemy.orm import Session

from app.core import audit

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

sys_user = Table(
    "sys_user",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("real_name", String(64)),
    Column("user_type", String(16)),
    Column("role_id", BigInteger),
    Column("department", String(128)),
    Column("status", String(16)),
)

sys_role = Table(
    "sys_role",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("role_code", String(32)),
    Column("status", Integer),
)

sys_organization = Table(
    "sys_organization",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("org_name", String(128)),
    Column("status", Integer),
)

# 按人按日查询走 uk_employee_date；列表与汇总走 idx_report_date。
employee_daily_report = Table(
    "employee_daily_report",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("employee_id", BigInteger),
    Column("report_date", Date),
    Column("raw_content", Text),
    Column("content", Text),
    Column("key_progress", JSON),
    Column("risks", JSON),
    Column("next_plan", Text),
    Column("status", String(16)),
    Column("create_time", DateTime),
    Column("first_submitted_time", DateTime),
    Column("revision_deadline", DateTime),
    Column("version_count", Integer),
    Column("last_modified_time", DateTime),
)

employee_daily_report_history = Table(
    "employee_daily_report_history",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("report_id", BigInteger),
    Column("version_no", Integer),
    Column("action", String(16)),
    Column("raw_content", Text),
    Column("content", Text),
    Column("key_progress", JSON),
    Column("risks", JSON),
    Column("next_plan", Text),
    Column("actor_employee_id", BigInteger),
    Column("reopen_until", DateTime),
    Column("create_time", DateTime),
)


def get_report(db: Session, report_id: int):
    return db.execute(
        select(employee_daily_report).where(employee_daily_report.c.id == report_id)
    ).mappings().one_or_none()


def get_report_locked(db: Session, report_id: int):
    stmt = (
        select(employee_daily_report)
        .where(employee_daily_report.c.id == report_id)
        .with_for_update()
    )
    return db.execute(stmt).mappings().one_or_none()


def find_by_date(db: Session, employee_id: int, report_date):
    stmt = select(employee_daily_report).where(
        employee_daily_report.c.employee_id == employee_id,
        employee_daily_report.c.report_date == report_date,
    )
    return db.execute(stmt).mappings().one_or_none()


def insert_report(db: Session, values: dict) -> int:
    result = audit.insert_row(db, employee_daily_report, values)
    return int(result.inserted_primary_key[0])


def update_report(db: Session, report_id: int, values: dict) -> None:
    audit.update_rows(
        db, employee_daily_report, employee_daily_report.c.id == report_id, values
    )


def get_max_version_no(db: Session, report_id: int) -> int | None:
    stmt = select(func.max(employee_daily_report_history.c.version_no)).where(
        employee_daily_report_history.c.report_id == report_id
    )
    return db.execute(stmt).scalar_one_or_none()


def insert_history(db: Session, values: dict) -> int:
    result = audit.insert_row(db, employee_daily_report_history, values)
    return int(result.inserted_primary_key[0])


def list_history(db: Session, report_id: int):
    stmt = (
        select(
            employee_daily_report_history,
            sys_user.c.real_name.label("actor_name"),
        )
        .join(
            sys_user,
            sys_user.c.id == employee_daily_report_history.c.actor_employee_id,
            isouter=True,
        )
        .where(employee_daily_report_history.c.report_id == report_id)
        .order_by(
            employee_daily_report_history.c.create_time,
            employee_daily_report_history.c.id,
        )
    )
    return db.execute(stmt).mappings().all()


def list_department_manager_ids(
    db: Session, department: str, *, exclude_employee_id: int,
) -> list[int]:
    stmt = (
        select(sys_user.c.id)
        .join(sys_role, sys_role.c.id == sys_user.c.role_id)
        .where(
            sys_role.c.role_code == "manager",
            sys_user.c.status == "normal",
            sys_user.c.department == department,
            sys_user.c.id != exclude_employee_id,
        )
        .order_by(sys_user.c.id)
    )
    return list(db.execute(stmt).scalars().all())


def get_employee_name(db: Session, employee_id: int) -> str | None:
    stmt = select(sys_user.c.real_name).where(sys_user.c.id == employee_id)
    return db.execute(stmt).scalar_one_or_none()


def count_reports(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(employee_daily_report).where(*conditions)
    return db.execute(stmt).scalar_one()


def list_reports(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    desc = sort[1] if sort else True
    stmt = (
        select(employee_daily_report)
        .where(*conditions)
        .order_by(
            (employee_daily_report.c.report_date.desc() if desc
             else employee_daily_report.c.report_date.asc()),
            employee_daily_report.c.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    return db.execute(stmt).mappings().all()


def get_employee_department(db: Session, user_id: int) -> str | None:
    stmt = select(sys_user.c.department).where(sys_user.c.id == user_id, sys_user.c.user_type == "employee")
    return db.execute(stmt).scalar_one_or_none()


def resolve_department_name(db: Session, department_id: int) -> str | None:
    stmt = select(sys_organization.c.org_name).where(
        sys_organization.c.id == department_id,
        sys_organization.c.status == 1,
    )
    return db.execute(stmt).scalar_one_or_none()
