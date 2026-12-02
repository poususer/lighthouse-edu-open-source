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
from app.modules.material.repository import student_material
from app.modules.notification.repository import notification_log
from app.modules.todo.repository import todo_item
from tests.factories import make_user


@pytest.fixture
def db_engine(tmp_path):
    # Per-test database; independent request sessions see only this test's commits.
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
                password_hash TEXT NOT NULL,
                must_change_password INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.exec_driver_sql("""
            CREATE TABLE student_info (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE)
        """)
        conn.execute(text("INSERT INTO sys_role (role_code) VALUES (:role)"),
                     [{"role": r} for r in ("admin", "employee", "manager", "team_leader", "student")])
    audit_metadata.create_all(engine)
    student_material.create(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def lead_messages(db_engine):
    notification_log.create(db_engine)
    todo_item.create(db_engine)


@pytest.fixture
def db(db_engine):
    with Session(db_engine) as session:
        yield session


@pytest.fixture
def client(db_engine, monkeypatch):
    def test_session():
        with Session(db_engine) as session:
            audit.bind_engine(db_engine)
            yield session

    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    get_settings.cache_clear()
    monkeypatch.setitem(app.dependency_overrides, get_db, test_session)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        get_settings.cache_clear()


@pytest.fixture
def admin(db):
    return make_user(db, role="admin")


@pytest.fixture
def employee(db):
    return make_user(db, role="employee")


@pytest.fixture
def student(db):
    return make_user(db, role="student")


def _login(client, account):
    response = client.post("/api/v1/auth/login",
                           json={"username": account.username, "password": account.password})
    assert response.status_code == 200
    return response.json()["access_token"]


@pytest.fixture
def admin_token(client, admin):
    return _login(client, admin)


@pytest.fixture
def employee_token(client, employee):
    return _login(client, employee)


@pytest.fixture
def student_token(client, student):
    return _login(client, student)
