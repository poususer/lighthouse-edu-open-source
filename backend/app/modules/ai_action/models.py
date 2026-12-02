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

ai_action_execution = Table(
    "ai_action_execution",
    metadata,
    Column("id", _PK, primary_key=True, autoincrement=True),
    Column("idempotency_key", String(64), nullable=False, unique=True),
    Column("actor_user_id", BigInteger, nullable=False),
    Column("chat_session_id", String(64)),
    Column("action", String(64), nullable=False),
    Column("result_json", JSON, nullable=False),
    Column("create_time", DateTime, nullable=False),
    Index("idx_ai_action_actor_time", "actor_user_id", "create_time"),
)
