"""材料模板与模板条目。

模板是公司共享的清单，不含空白文件；套用时由 material 服务把条目复制成
学生材料。所有新增/修改都走 audit.insert_row / audit.update_rows。
"""

from sqlalchemy import JSON, BigInteger, Column, DateTime, Integer, MetaData, String, Table, delete, select
from sqlalchemy.orm import Session

from app.core import audit

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

material_template = Table(
    "material_template",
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

material_template_item = Table(
    "material_template_item",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("template_id", BigInteger, nullable=False),
    Column("name", String(255), nullable=False),
    Column("description", String(500)),
    Column("required", Integer, nullable=False, server_default="1"),
    Column("format_hint", String(200)),
    Column("sort_order", Integer, nullable=False, server_default="0"),
)


def list_templates(db: Session):
    stmt = (
        select(material_template)
        .where(material_template.c.status == "active")
        .order_by(material_template.c.id.desc())
    )
    return db.execute(stmt).mappings().all()


def get_template(db: Session, template_id: int, *, active_only: bool = True):
    stmt = select(material_template).where(material_template.c.id == template_id)
    if active_only:
        stmt = stmt.where(material_template.c.status == "active")
    return db.execute(stmt).mappings().one_or_none()


def items_for(db: Session, template_id: int):
    stmt = (
        select(material_template_item)
        .where(material_template_item.c.template_id == template_id)
        .order_by(material_template_item.c.sort_order.asc(), material_template_item.c.id.asc())
    )
    return db.execute(stmt).mappings().all()


def insert_template(db: Session, values: dict) -> int:
    result = audit.insert_row(db, material_template, values)
    return int(result.inserted_primary_key[0])


def insert_item(db: Session, values: dict) -> int:
    result = audit.insert_row(db, material_template_item, values)
    return int(result.inserted_primary_key[0])


def update_template(db: Session, template_id: int, values: dict) -> None:
    audit.update_rows(db, material_template, material_template.c.id == template_id, values)


def replace_items(db: Session, template_id: int, items: list[dict]) -> None:
    """整体替换模板条目。

    条目是模板的从属数据，没有独立生命周期；这里先删后插，删除本身由本次
    PATCH 的请求级审计覆盖（与 15C 未上传材料的硬删除同一口径）。
    """
    db.execute(
        delete(material_template_item).where(material_template_item.c.template_id == template_id)
    )
    for sort_order, item in enumerate(items):
        insert_item(db, {
            "template_id": template_id,
            "name": item["name"],
            "description": item.get("description"),
            "required": 1 if item.get("required", True) else 0,
            "format_hint": item.get("format_hint"),
            "sort_order": sort_order,
        })
