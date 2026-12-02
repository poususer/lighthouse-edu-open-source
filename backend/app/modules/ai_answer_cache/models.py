from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Date,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData()
_PK = BigInteger().with_variant(Integer, "sqlite")

ai_answer_cache = Table(
    "ai_answer_cache",
    metadata,
    Column("id", _PK, primary_key=True, autoincrement=True),
    Column("cache_key", String(64), nullable=False, unique=True),
    Column("channel", String(16), nullable=False),
    Column("access_scope", String(32), nullable=False),
    Column("knowledge_domain", String(64), nullable=False),
    Column("normalized_question", String(512), nullable=False),
    Column("answer", Text, nullable=False),
    Column("citations", JSON, nullable=False),
    Column("source_metadata", JSON, nullable=False),
    Column("hit_count", Integer, nullable=False, default=0),
    Column("last_hit_time", DateTime),
    Column("expire_time", DateTime, nullable=False),
    Column("create_time", DateTime, nullable=False),
    Column("update_time", DateTime, nullable=False),
    Index(
        "idx_ai_answer_cache_scope",
        "channel",
        "access_scope",
        "knowledge_domain",
        "expire_time",
    ),
    Index("idx_ai_answer_cache_last_hit", "last_hit_time"),
)

ai_answer_cache_metric = Table(
    "ai_answer_cache_metric",
    metadata,
    Column("id", _PK, primary_key=True, autoincrement=True),
    Column("metric_date", Date, nullable=False),
    Column("channel", String(16), nullable=False),
    Column("access_scope", String(32), nullable=False),
    Column("knowledge_domain", String(64), nullable=False),
    Column("lookup_count", Integer, nullable=False, default=0),
    Column("hit_count", Integer, nullable=False, default=0),
    Column("miss_count", Integer, nullable=False, default=0),
    Column("bypass_count", Integer, nullable=False, default=0),
    Column("store_count", Integer, nullable=False, default=0),
    Column("update_time", DateTime, nullable=False),
    UniqueConstraint(
        "metric_date",
        "channel",
        "access_scope",
        "knowledge_domain",
        name="uk_ai_answer_cache_metric_day",
    ),
    Index("idx_ai_answer_cache_metric_scope", "channel", "access_scope", "metric_date"),
)
