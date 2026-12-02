from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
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

# 列表走 idx_status / idx_category；关键词为包含匹配，无可用索引。
course_project = Table(
    "course_project",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("project_name", String(255)),
    Column("category", String(64)),
    Column("description", Text),
    Column("target_audience", String(255)),
    Column("price", Numeric(10, 2)),
    Column("duration", String(64)),
    Column("tags", JSON),
    Column("status", Integer),
    Column("create_time", DateTime),
    Column("update_time", DateTime),
)


_COURSE_SORT = {
    "create_time": course_project.c.create_time,
    "price": course_project.c.price,
    "project_name": course_project.c.project_name,
}


def get_course(db: Session, course_id: int):
    return db.execute(select(course_project)
                      .where(course_project.c.id == course_id)).mappings().one_or_none()


def count_courses(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(course_project).where(*conditions)
    return db.execute(stmt).scalar_one()


def list_courses(db: Session, conditions: list, offset: int, limit: int, *, sort=None):
    order = _COURSE_SORT[sort[0]] if sort else course_project.c.create_time
    desc = sort[1] if sort else True
    stmt = (select(course_project).where(*conditions)
            .order_by(order.desc() if desc else order.asc(), course_project.c.id.desc())
            .offset(offset).limit(limit))
    return db.execute(stmt).mappings().all()


def insert_course(db: Session, values: dict) -> int:
    result = audit.insert_row(db, course_project, values)
    return int(result.inserted_primary_key[0])


def update_course(db: Session, course_id: int, values: dict) -> None:
    audit.update_rows(db, course_project, course_project.c.id == course_id, values)
