import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.db.session import get_db
from app.main import app
from app.modules.audit.models import metadata as audit_metadata
from app.modules.feedback import repository as feedback_repository
from app.modules.material.repository import student_material
from app.modules.notification import repository as notification_repository
from app.modules.notification import service as notification_service
from app.modules.psych import repository as psych_repository
from app.modules.score import repository as score_repository
from app.modules.student_service import repository as student_repository
from app.modules.todo import repository as todo_repository
from app.modules.todo import service as todo_service

from tests.student_service.helpers import SERVICE_TOKEN


@pytest.fixture
def db_engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.sqlite'}")
    with engine.begin() as conn:
        conn.exec_driver_sql("""
            CREATE TABLE sys_role (
                id INTEGER PRIMARY KEY, role_code TEXT NOT NULL UNIQUE, status INTEGER DEFAULT 1
            )
        """)
        conn.exec_driver_sql("""
            CREATE TABLE sys_user (
                id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, real_name TEXT NOT NULL,
                user_type TEXT NOT NULL, role_id INTEGER, status TEXT NOT NULL, department TEXT,
                password_hash TEXT NOT NULL, contact_info TEXT, create_time DATETIME,
                must_change_password INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.execute(text("INSERT INTO sys_role (role_code) VALUES (:role)"),
                     [{"role": r} for r in ("admin", "employee", "manager", "team_leader", "student")])
    audit_metadata.create_all(engine)
    student_repository.metadata.create_all(engine)
    feedback_repository.metadata.create_all(engine)
    psych_repository.metadata.create_all(engine)
    score_repository.metadata.create_all(engine)
    todo_repository.metadata.create_all(engine)
    notification_repository.metadata.create_all(engine)
    student_material.create(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db(db_engine):
    with Session(db_engine) as session:
        yield session


@pytest.fixture(autouse=True)
def wire_write_engines(db_engine, monkeypatch):
    # notify() and create_todo() open their own session, as they do in production.
    monkeypatch.setattr(notification_service, "get_engine", lambda: db_engine)
    monkeypatch.setattr(todo_service, "get_engine", lambda: db_engine)


@pytest.fixture
def client(db_engine, monkeypatch):
    def test_session():
        with Session(db_engine) as session:
            audit.bind_engine(db_engine)
            yield session

    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("AI_SERVICE_TOKEN", SERVICE_TOKEN)
    get_settings.cache_clear()
    monkeypatch.setitem(app.dependency_overrides, get_db, test_session)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        get_settings.cache_clear()
