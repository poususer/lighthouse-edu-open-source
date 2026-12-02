from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
)

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")


audit_log = Table(
    "audit_log",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("request_id", String(64), nullable=False),
    Column("operation_id", String(64), nullable=False),
    Column("action", String(32), nullable=False),
    Column("actor_kind", String(16), nullable=False),
    Column("actor_user_id", BigInteger),
    Column("actor_key", String(128)),
    Column("chat_session_id", String(64)),
    Column("source_ip", String(45)),
    Column("http_method", String(8), nullable=False),
    Column("path", String(512), nullable=False),
    Column("object_type", String(64)),
    Column("object_id", String(64)),
    Column("result", String(16), nullable=False),
    Column("error_code", String(64)),
    Column("duration_ms", Integer, nullable=False),
    Column("create_time", DateTime, nullable=False),
    Index("idx_audit_actor_time", "actor_user_id", "create_time"),
    Index("idx_audit_object_time", "object_type", "object_id", "create_time"),
    Index("idx_audit_time", "create_time"),
)


audit_change = Table(
    "audit_change",
    metadata,
    Column("id", _PK, primary_key=True),
    Column("audit_id", BigInteger, nullable=False),
    Column("object_type", String(64), nullable=False),
    Column("object_id", String(64)),
    Column("row_action", String(16), nullable=False),
    Column("field_name", String(128), nullable=False),
    Column("old_value", JSON),
    Column("new_value", JSON),
    Column("value_redacted", Integer, nullable=False, server_default="0"),
    Index("idx_audit_change_audit", "audit_id"),
    Index("idx_audit_change_object", "object_type", "object_id"),
)
