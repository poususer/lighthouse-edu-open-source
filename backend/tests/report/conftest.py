import json
from datetime import datetime, timedelta, timezone
from secrets import token_hex

import pytest
from sqlalchemy import text

from app.core.security import hash_password
from tests.factories import TestAccount

CST = timezone(timedelta(hours=8))
TODAY = datetime.now(CST).date()

_SCHEMA = [
    """
    CREATE TABLE sys_organization (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        org_name TEXT NOT NULL,
        parent_id INTEGER,
        org_level INTEGER NOT NULL DEFAULT 2,
        manager_id INTEGER,
        sort_order INTEGER NOT NULL DEFAULT 0,
        status INTEGER NOT NULL DEFAULT 1
    )
    """,
    """
    CREATE TABLE employee_daily_report (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id INTEGER NOT NULL,
        report_date DATE NOT NULL,
        raw_content TEXT,
        content TEXT NOT NULL,
        key_progress JSON,
        risks JSON,
        next_plan TEXT,
        status TEXT NOT NULL DEFAULT 'draft',
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        first_submitted_time DATETIME,
        revision_deadline DATETIME,
        version_count INTEGER NOT NULL DEFAULT 0,
        last_modified_time DATETIME,
        UNIQUE (employee_id, report_date)
    )
    """,
    """
    CREATE TABLE employee_daily_report_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_id INTEGER NOT NULL,
        version_no INTEGER,
        action TEXT NOT NULL,
        raw_content TEXT,
        content TEXT,
        key_progress JSON,
        risks JSON,
        next_plan TEXT,
        actor_employee_id INTEGER NOT NULL,
        reopen_until DATETIME,
        create_time DATETIME NOT NULL,
        UNIQUE (report_id, version_no)
    )
    """,
    """
    CREATE TABLE notification_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        notification_type TEXT NOT NULL,
        related_type TEXT,
        related_id INTEGER,
        title TEXT NOT NULL,
        content TEXT NOT NULL,
        channel TEXT NOT NULL DEFAULT 'system',
        status TEXT NOT NULL DEFAULT 'sent',
        error_message TEXT,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        read_time DATETIME
    )
    """,
]


@pytest.fixture(autouse=True)
def _report_schema(db_engine):
    with db_engine.begin() as conn:
        for statement in _SCHEMA:
            conn.exec_driver_sql(statement)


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


def make_report(
    db,
    employee_id: int,
    report_date=None,
    *,
    raw_content="口述内容",
    content="整理后的内容",
    status="draft",
    key_progress=None,
    risks=None,
    next_plan=None,
) -> int:
    values = {
        "employee_id": employee_id,
        "report_date": (report_date or TODAY).isoformat(),
        "raw_content": raw_content,
        "content": content,
        "key_progress": json.dumps(key_progress, ensure_ascii=False)
        if key_progress is not None else None,
        "risks": json.dumps(risks, ensure_ascii=False) if risks is not None else None,
        "next_plan": next_plan,
        "status": status,
        "create_time": datetime.now(CST).replace(tzinfo=None).isoformat(sep=" "),
    }
    columns = ", ".join(values)
    placeholders = ", ".join(f":{key}" for key in values)
    result = db.execute(
        text(f"INSERT INTO employee_daily_report ({columns}) VALUES ({placeholders})"), values,
    )
    db.commit()
    return int(result.lastrowid)


def make_department(db, name: str) -> int:
    result = db.execute(
        text("INSERT INTO sys_organization (org_name, status) VALUES (:name, 1)"),
        {"name": name},
    )
    db.commit()
    return int(result.lastrowid)


def expire_report(db, report_id: int) -> None:
    db.execute(
        text(
            "UPDATE employee_daily_report "
            "SET revision_deadline = :deadline WHERE id = :id"
        ),
        {
            "deadline": (datetime.now(CST) - timedelta(seconds=1))
            .replace(tzinfo=None)
            .isoformat(sep=" "),
            "id": report_id,
        },
    )
    db.commit()
