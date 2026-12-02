from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)


metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

ai_answer_feedback = Table(
    "ai_answer_feedback",
    metadata,
    Column("id", _PK, primary_key=True, autoincrement=True),
    Column("session_id", String(64), nullable=False),
    Column("actor_user_id", BigInteger),
    Column("channel", String(16), nullable=False),
    Column("rating", Integer, nullable=False),
    Column("comment", String(1000)),
    Column("question", Text),
    Column("answer", Text),
    Column("status", String(16), nullable=False),
    Column("resolution_note", String(1000)),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
    Index("idx_ai_feedback_session_time", "session_id", "create_time"),
    Index("idx_ai_feedback_queue", "status", "rating", "create_time"),
    Index("idx_ai_feedback_channel_time", "channel", "create_time"),
)

ai_action_metric = Table(
    "ai_action_metric",
    metadata,
    Column("id", _PK, primary_key=True, autoincrement=True),
    Column("event", String(16), nullable=False),
    Column("action", String(64), nullable=False),
    Column("actor_user_id", BigInteger, nullable=False),
    Column("outcome", String(16), nullable=False),
    Column("duration_ms", Integer, nullable=False),
    Column("error_code", String(64)),
    Column("create_time", DateTime, nullable=False),
    Index("idx_ai_action_metric_time", "event", "create_time"),
    Index("idx_ai_action_metric_action_time", "action", "create_time"),
)
