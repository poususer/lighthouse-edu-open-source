from datetime import date, datetime
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.modules.ai_answer_cache.models import (
    ai_answer_cache,
    ai_answer_cache_metric,
)


def find_active(db: Session, cache_key: str, now: datetime):
    return db.execute(
        select(ai_answer_cache).where(
            ai_answer_cache.c.cache_key == cache_key,
            ai_answer_cache.c.expire_time > now,
        )
    ).mappings().one_or_none()


def increment_hit(db: Session, cache_key: str, now: datetime) -> None:
    db.execute(
        update(ai_answer_cache)
        .where(ai_answer_cache.c.cache_key == cache_key)
        .values(
            hit_count=ai_answer_cache.c.hit_count + 1,
            last_hit_time=now,
            update_time=now,
        )
    )


def upsert(db: Session, values: dict[str, Any]) -> None:
    table = ai_answer_cache
    updates = {
        key: values[key]
        for key in (
            "answer",
            "citations",
            "source_metadata",
            "expire_time",
            "update_time",
        )
    }
    if db.get_bind().dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert as mysql_insert

        statement = mysql_insert(table).values(**values)
        statement = statement.on_duplicate_key_update(**updates)
    elif db.get_bind().dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        statement = sqlite_insert(table).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=["cache_key"],
            set_=updates,
        )
    else:
        existing = db.execute(
            select(table.c.id).where(table.c.cache_key == values["cache_key"])
        ).scalar_one_or_none()
        if existing is None:
            db.execute(table.insert().values(**values))
        else:
            db.execute(
                update(table)
                .where(table.c.cache_key == values["cache_key"])
                .values(**updates)
            )
        return
    db.execute(statement)


def entry_scope_stats(
    db: Session,
    *,
    now: datetime,
    channel: str | None,
    access_scope: str | None,
    knowledge_domain: str | None,
):
    conditions = []
    if channel:
        conditions.append(ai_answer_cache.c.channel == channel)
    if access_scope:
        conditions.append(ai_answer_cache.c.access_scope == access_scope)
    if knowledge_domain:
        conditions.append(
            ai_answer_cache.c.knowledge_domain == knowledge_domain
        )
    active = case((ai_answer_cache.c.expire_time > now, 1), else_=0)
    return db.execute(
        select(
            ai_answer_cache.c.channel,
            ai_answer_cache.c.access_scope,
            ai_answer_cache.c.knowledge_domain,
            func.sum(active).label("active_entries"),
            func.sum(case((ai_answer_cache.c.expire_time <= now, 1), else_=0)).label(
                "expired_entries"
            ),
            func.coalesce(func.sum(ai_answer_cache.c.hit_count), 0).label(
                "cached_hit_count"
            ),
        )
        .where(*conditions)
        .group_by(
            ai_answer_cache.c.channel,
            ai_answer_cache.c.access_scope,
            ai_answer_cache.c.knowledge_domain,
        )
    ).mappings().all()


def metric_scope_stats(
    db: Session,
    *,
    channel: str | None,
    access_scope: str | None,
    knowledge_domain: str | None,
):
    conditions = []
    if channel:
        conditions.append(ai_answer_cache_metric.c.channel == channel)
    if access_scope:
        conditions.append(ai_answer_cache_metric.c.access_scope == access_scope)
    if knowledge_domain:
        conditions.append(
            ai_answer_cache_metric.c.knowledge_domain == knowledge_domain
        )
    return db.execute(
        select(
            ai_answer_cache_metric.c.channel,
            ai_answer_cache_metric.c.access_scope,
            ai_answer_cache_metric.c.knowledge_domain,
            func.coalesce(func.sum(ai_answer_cache_metric.c.lookup_count), 0).label(
                "lookup_count"
            ),
            func.coalesce(func.sum(ai_answer_cache_metric.c.hit_count), 0).label(
                "hit_count"
            ),
            func.coalesce(func.sum(ai_answer_cache_metric.c.miss_count), 0).label(
                "miss_count"
            ),
            func.coalesce(func.sum(ai_answer_cache_metric.c.bypass_count), 0).label(
                "bypass_count"
            ),
            func.coalesce(func.sum(ai_answer_cache_metric.c.store_count), 0).label(
                "store_count"
            ),
        )
        .where(*conditions)
        .group_by(
            ai_answer_cache_metric.c.channel,
            ai_answer_cache_metric.c.access_scope,
            ai_answer_cache_metric.c.knowledge_domain,
        )
    ).mappings().all()


def increment_metric(
    db: Session,
    *,
    metric_date: date,
    channel: str,
    access_scope: str,
    knowledge_domain: str,
    field: str,
    now: datetime,
) -> None:
    if field not in {"lookup_count", "hit_count", "miss_count", "bypass_count", "store_count"}:
        raise ValueError("unsupported cache metric field")
    table = ai_answer_cache_metric
    values = {
        "metric_date": metric_date,
        "channel": channel,
        "access_scope": access_scope,
        "knowledge_domain": knowledge_domain,
        "lookup_count": 0,
        "hit_count": 0,
        "miss_count": 0,
        "bypass_count": 0,
        "store_count": 0,
        "update_time": now,
    }
    values[field] = 1
    updates = {
        field: getattr(table.c, field) + 1,
        "update_time": now,
    }
    if db.get_bind().dialect.name == "mysql":
        from sqlalchemy.dialects.mysql import insert as mysql_insert

        statement = mysql_insert(table).values(**values)
        statement = statement.on_duplicate_key_update(**updates)
    elif db.get_bind().dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        statement = sqlite_insert(table).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[
                "metric_date",
                "channel",
                "access_scope",
                "knowledge_domain",
            ],
            set_=updates,
        )
    else:
        updated = db.execute(
            update(table)
            .where(
                table.c.metric_date == metric_date,
                table.c.channel == channel,
                table.c.access_scope == access_scope,
                table.c.knowledge_domain == knowledge_domain,
            )
            .values(**updates)
        )
        if updated.rowcount == 0:
            db.execute(table.insert().values(**values))
        return
    db.execute(statement)


def delete_entry(db: Session, cache_key: str) -> int:
    result = db.execute(
        ai_answer_cache.delete().where(ai_answer_cache.c.cache_key == cache_key)
    )
    return int(result.rowcount or 0)


def delete_scope(
    db: Session,
    *,
    channel: str,
    access_scope: str | None,
    knowledge_domain: str | None,
) -> int:
    conditions = [ai_answer_cache.c.channel == channel]
    if access_scope:
        conditions.append(ai_answer_cache.c.access_scope == access_scope)
    if knowledge_domain:
        conditions.append(ai_answer_cache.c.knowledge_domain == knowledge_domain)
    result = db.execute(ai_answer_cache.delete().where(*conditions))
    return int(result.rowcount or 0)
