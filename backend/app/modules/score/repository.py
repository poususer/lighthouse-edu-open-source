from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    func,
    select,
)
from sqlalchemy.orm import Session

from app.core import audit

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

student_score = Table(
    "student_score",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("student_id", BigInteger, nullable=False),
    Column("course_name", String(128), nullable=False),
    Column("score", Numeric(5, 2), nullable=False),
    Column("semester", String(32), nullable=False),
    Column("credit", Numeric(3, 1)),
    Column("recorded_by", BigInteger),
    Column("create_time", DateTime, nullable=False),
)


def get_score(db: Session, score_id: int):
    return db.execute(
        select(student_score).where(student_score.c.id == score_id)
    ).mappings().one_or_none()


def find_score(db: Session, student_id: int, course_name: str, semester: str):
    stmt = select(student_score.c.id).where(
        student_score.c.student_id == student_id,
        student_score.c.course_name == course_name,
        student_score.c.semester == semester,
    )
    return db.execute(stmt).first()


def insert_score(db: Session, values: dict) -> int:
    result = audit.insert_row(db, student_score, values)
    return int(result.inserted_primary_key[0])


def list_scores(db: Session, conditions: list):
    stmt = (
        select(student_score)
        .where(*conditions)
        .order_by(student_score.c.create_time.desc(), student_score.c.id.desc())
    )
    return db.execute(stmt).mappings().all()


def count_scores(db: Session, conditions: list) -> int:
    stmt = select(func.count()).select_from(student_score).where(*conditions)
    return int(db.execute(stmt).scalar_one())


def update_score(db: Session, score_id: int, values: dict) -> None:
    audit.update_rows(db, student_score, student_score.c.id == score_id, values)
