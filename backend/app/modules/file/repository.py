from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, select

from app.core import audit
from app.modules.lead.repository import sys_user

files = Table(
    "uploaded_file", MetaData(),
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True),
    Column("file_key", String(36), unique=True), Column("original_name", String(255)),
    Column("content_type", String(128)), Column("size", BigInteger),
    Column("rel_path", String(512)), Column("uploader_id", BigInteger),
)


def save(db, values, commit=True):
    audit.insert_row(db, files, values)
    if commit:
        db.commit()


def find(db, key):
    stmt = select(files, sys_user.c.department).select_from(
        files.outerjoin(sys_user, files.c.uploader_id == sys_user.c.id)
    ).where(files.c.file_key == key)
    return db.execute(stmt).mappings().one_or_none()
