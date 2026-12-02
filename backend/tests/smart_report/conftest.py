from datetime import datetime, timedelta, timezone

import pytest

CST = timezone(timedelta(hours=8))
NOW = datetime.now(CST).replace(tzinfo=None)
TODAY = NOW.date()

_SCHEMA = [
    """
    CREATE TABLE report_generation (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_type TEXT NOT NULL,
        report_title TEXT NOT NULL,
        report_content JSON,
        report_html TEXT,
        period_start DATE,
        period_end DATE,
        generated_by INTEGER,
        status TEXT NOT NULL DEFAULT 'generating',
        error_message TEXT,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE crm_lead (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT NOT NULL,
        contact_info TEXT,
        gender TEXT,
        age INTEGER,
        education_level TEXT,
        intended_country TEXT,
        intended_major TEXT,
        customer_profile_id INTEGER,
        source_channel TEXT,
        status TEXT NOT NULL DEFAULT 'new',
        owner_employee_id INTEGER,
        last_contact_time DATETIME,
        lost_reason TEXT,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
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
        contact_info TEXT,
        background_info JSON,
        match_result TEXT,
        matched_product TEXT,
        match_score NUMERIC,
        match_reason TEXT,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE employee_daily_report (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id INTEGER NOT NULL,
        report_date DATE NOT NULL,
        content TEXT NOT NULL,
        key_progress JSON,
        risks JSON,
        next_plan TEXT,
        status TEXT NOT NULL DEFAULT 'draft',
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE student_psych_record (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        emotion_tag TEXT,
        emotion_score INTEGER,
        record_date DATE NOT NULL,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE student_psych_alert (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        trigger_reason TEXT NOT NULL,
        risk_level TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        resolved_time DATETIME,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE student_feedback_ticket (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        ticket_type TEXT NOT NULL DEFAULT 'complaint',
        category TEXT,
        title TEXT,
        content TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        priority TEXT NOT NULL DEFAULT 'medium',
        assignee_id INTEGER,
        solution TEXT,
        satisfaction INTEGER,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
]


@pytest.fixture
def smart_db(db_engine):
    with db_engine.begin() as conn:
        for ddl in _SCHEMA:
            conn.exec_driver_sql(ddl)
    return db_engine
