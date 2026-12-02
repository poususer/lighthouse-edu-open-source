from secrets import token_hex

import pytest
from sqlalchemy import text

from app.core.security import hash_password
from tests.factories import TestAccount

_SCHEMA = [
    """
    CREATE TABLE crm_lead (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT NOT NULL,
        contact_info TEXT,
        contact_normalized TEXT GENERATED ALWAYS AS
            (nullif(replace(replace(contact_info, ' ', ''), '-', ''), '')) VIRTUAL UNIQUE,
        chat_session_id TEXT,
        gender TEXT DEFAULT 'U',
        age INTEGER,
        education_level TEXT,
        intended_country TEXT,
        intended_major TEXT,
        background_info TEXT,
        customer_profile_id INTEGER,
        source_channel TEXT,
        status TEXT NOT NULL DEFAULT 'new',
        owner_employee_id INTEGER,
        student_id INTEGER UNIQUE,
        pool_since DATETIME,
        last_contact_time DATETIME,
        lost_reason TEXT,
        remark TEXT,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        update_time DATETIME
    )
    """,
    """
    CREATE TABLE crm_follow_up (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lead_id INTEGER NOT NULL,
        employee_id INTEGER NOT NULL,
        follow_type TEXT,
        content TEXT NOT NULL,
        next_plan TEXT,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE customer_profile (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT,
        background_info TEXT,
        match_result TEXT,
        matched_product TEXT,
        match_score REAL,
        match_reason TEXT,
        recommended_programs TEXT
    )
    """,
    "ALTER TABLE sys_user ADD COLUMN contact_info TEXT",
    "ALTER TABLE sys_user ADD COLUMN create_time DATETIME",
    "ALTER TABLE student_info ADD COLUMN student_no TEXT",
    "ALTER TABLE student_info ADD COLUMN school TEXT",
    "ALTER TABLE student_info ADD COLUMN major TEXT",
    "ALTER TABLE student_info ADD COLUMN grade TEXT",
    "ALTER TABLE student_info ADD COLUMN abroad_country TEXT",
    "ALTER TABLE student_info ADD COLUMN class_teacher_id INTEGER",
    "ALTER TABLE student_info ADD COLUMN enroll_date DATE",
    "ALTER TABLE student_info ADD COLUMN status TEXT NOT NULL DEFAULT 'active'",
    "ALTER TABLE student_info ADD COLUMN create_time DATETIME",
    "ALTER TABLE student_info ADD COLUMN update_time DATETIME",
]


@pytest.fixture(autouse=True)
def _lead_schema(db_engine, lead_messages):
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


def make_lead(db, owner_id: int, **overrides) -> int:
    values = {"customer_name": "测试客户", "status": "new", "owner_employee_id": owner_id}
    values.update(overrides)
    columns = ", ".join(values)
    placeholders = ", ".join(f":{key}" for key in values)
    result = db.execute(text(f"INSERT INTO crm_lead ({columns}) VALUES ({placeholders})"), values)
    db.commit()
    return int(result.lastrowid)


def make_follow_up(db, lead_id: int, employee_id: int, content: str = "已联系") -> int:
    result = db.execute(text("""
        INSERT INTO crm_follow_up (lead_id, employee_id, follow_type, content)
        VALUES (:lead_id, :employee_id, 'phone', :content)
    """), {"lead_id": lead_id, "employee_id": employee_id, "content": content})
    db.commit()
    return int(result.lastrowid)


def make_profile(db, **values) -> int:
    columns = ", ".join(values)
    placeholders = ", ".join(f":{key}" for key in values)
    result = db.execute(text(f"INSERT INTO customer_profile ({columns}) VALUES ({placeholders})"),
                        values)
    db.commit()
    return int(result.lastrowid)
