from datetime import datetime, timedelta, timezone
from secrets import token_hex

import pytest
from sqlalchemy import text

from app.core.security import hash_password
from tests.factories import TestAccount

_CST = timezone(timedelta(hours=8))

_SCHEMA = """
CREATE TABLE todo_item (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    assignee_id INTEGER NOT NULL,
    todo_type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    related_type TEXT,
    related_id INTEGER,
    priority TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'pending',
    due_time DATETIME,
    completed_time DATETIME,
    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_time DATETIME
)
"""


@pytest.fixture(autouse=True)
def _todo_schema(db_engine):
    with db_engine.begin() as conn:
        conn.exec_driver_sql(_SCHEMA)


def make_staff(db, *, role="employee", department="教务", status="normal") -> TestAccount:
    username = f"{role}-{token_hex(4)}"
    password = token_hex(16)
    user_type = role if role in {"student", "admin"} else "employee"
    result = db.execute(text("""
        INSERT INTO sys_user
            (username, real_name, user_type, role_id, status, department, password_hash)
        VALUES (:name, :name, :type, (SELECT id FROM sys_role WHERE role_code = :role),
                :status, :department, :password_hash)
    """), {"name": username, "type": user_type, "role": role, "status": status,
           "department": department, "password_hash": hash_password(password)})
    db.commit()
    return TestAccount(result.lastrowid, username, password)


def login(client, account: TestAccount) -> dict:
    response = client.post("/api/v1/auth/login",
                           json={"username": account.username, "password": account.password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_todo(
    db,
    assignee_id: int,
    *,
    todo_type="custom",
    title="测试待办",
    status="pending",
    priority="medium",
) -> int:
    result = db.execute(text("""
        INSERT INTO todo_item (assignee_id, todo_type, title, priority, status, create_time)
        VALUES (:assignee_id, :todo_type, :title, :priority, :status, :create_time)
    """), {"assignee_id": assignee_id, "todo_type": todo_type, "title": title,
           "priority": priority, "status": status,
           "create_time": datetime.now(_CST).replace(tzinfo=None).isoformat(sep=" ")})
    db.commit()
    return int(result.lastrowid)
