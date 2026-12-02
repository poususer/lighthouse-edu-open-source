from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().db_dsn, pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    with Session(get_engine()) as session:
        audit.bind_engine(session.get_bind())
        yield session
