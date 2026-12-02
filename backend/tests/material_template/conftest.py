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
from app.modules.file.repository import files
from app.modules.material.repository import student_material
from app.modules.material_template.repository import metadata as template_metadata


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
                password_hash TEXT NOT NULL,
                must_change_password INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.exec_driver_sql("""
            CREATE TABLE student_info (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE,
                student_no TEXT, school TEXT, major TEXT, grade TEXT, abroad_country TEXT,
                class_teacher_id INTEGER, enroll_date TEXT, status TEXT NOT NULL DEFAULT 'active',
                create_time DATETIME, update_time DATETIME
            )
        """)
        conn.exec_driver_sql("""
            CREATE TABLE application_progress (
                id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL,
                target_school TEXT NOT NULL, target_major TEXT, stage TEXT NOT NULL DEFAULT 'document_prep',
                progress_detail TEXT, deadline TEXT, next_action TEXT, handler_id INTEGER,
                create_time DATETIME, update_time DATETIME
            )
        """)
        conn.execute(text("INSERT INTO sys_role (role_code) VALUES (:role)"),
                     [{"role": r} for r in ("admin", "employee", "manager", "team_leader", "student")])
    files.create(engine)
    student_material.create(engine)
    template_metadata.create_all(engine)
    audit_metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db(db_engine):
    with Session(db_engine) as session:
        yield session


@pytest.fixture
def client(db_engine, tmp_path, monkeypatch):
    def test_session():
        with Session(db_engine) as session:
            audit.bind_engine(db_engine)
            yield session

    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    monkeypatch.setitem(app.dependency_overrides, get_db, test_session)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        get_settings.cache_clear()
