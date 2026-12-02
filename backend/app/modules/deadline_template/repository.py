"""学业节点模板与模板条目。"""

from sqlalchemy import JSON, BigInteger, Column, DateTime, Integer, MetaData, String, Table, delete, select
from sqlalchemy.orm import Session

from app.core import audit

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

deadline_template = Table(
    "deadline_template",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("name", String(200), nullable=False),
    Column("description", String(1000)),
    Column("school", String(128)),
    Column("country", String(64)),
    Column("source_file_id", BigInteger),
    Column("ai_raw_output", JSON),
    Column("creator_id", BigInteger, nullable=False),
    Column("status", String(16), nullable=False, server_default="active"),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
)

deadline_template_item = Table(
    "deadline_template_item",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("template_id", BigInteger, nullable=False),
    Column("title", String(255), nullable=False),
    Column("deadline_type", String(16), nullable=False, server_default="other"),
    Column("description", String(1000)),
    Column("offset_days", Integer, nullable=False, server_default="0"),
    Column("reminder_enabled", Integer, nullable=False, server_default="1"),
    Column("reminder_days", JSON),
    Column("sort_order", Integer, nullable=False, server_default="0"),
)


def list_templates(db: Session):
    return db.execute(
        select(deadline_template)
        .where(deadline_template.c.status == "active")
        .order_by(deadline_template.c.id.desc())
    ).mappings().all()


def get_template(db: Session, template_id: int, *, active_only: bool = True):
    stmt = select(deadline_template).where(deadline_template.c.id == template_id)
    if active_only:
        stmt = stmt.where(deadline_template.c.status == "active")
    return db.execute(stmt).mappings().one_or_none()


def items_for(db: Session, template_id: int):
    return db.execute(
        select(deadline_template_item)
        .where(deadline_template_item.c.template_id == template_id)
        .order_by(
            deadline_template_item.c.sort_order.asc(),
            deadline_template_item.c.id.asc(),
        )
    ).mappings().all()


def insert_template(db: Session, values: dict) -> int:
    result = audit.insert_row(db, deadline_template, values)
    return int(result.inserted_primary_key[0])


def insert_item(db: Session, values: dict) -> int:
    result = audit.insert_row(db, deadline_template_item, values)
    return int(result.inserted_primary_key[0])


def update_template(db: Session, template_id: int, values: dict) -> None:
    audit.update_rows(
        db,
        deadline_template,
        deadline_template.c.id == template_id,
        values,
    )


def replace_items(db: Session, template_id: int, items: list[dict]) -> None:
    db.execute(
        delete(deadline_template_item).where(
            deadline_template_item.c.template_id == template_id
        )
    )
    for sort_order, item in enumerate(items):
        insert_item(db, {
            "template_id": template_id,
            "title": item["title"],
            "deadline_type": item["deadline_type"],
            "description": item.get("description"),
            "offset_days": item["offset_days"],
            "reminder_enabled": 1 if item.get("reminder_enabled", True) else 0,
            "reminder_days": item.get("reminder_days", [7, 3, 1]),
            "sort_order": sort_order,
        })
