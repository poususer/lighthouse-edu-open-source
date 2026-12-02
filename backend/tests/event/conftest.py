from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from tests.lead.conftest import _SCHEMA as LEAD_SCHEMA

_SCHEMA = [
    """
    CREATE TABLE event_lecture (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_name TEXT NOT NULL,
        event_type TEXT NOT NULL,
        description TEXT,
        start_time DATETIME NOT NULL,
        end_time DATETIME,
        location TEXT,
        max_participants INTEGER,
        current_participants INTEGER NOT NULL DEFAULT 0,
        organizer_id INTEGER,
        status TEXT NOT NULL DEFAULT 'upcoming',
        checkin_code TEXT,
        checkin_enabled INTEGER NOT NULL DEFAULT 0,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        update_time DATETIME
    )
    """,
    """
    CREATE TABLE event_registration (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER NOT NULL,
        user_id INTEGER,
        customer_name TEXT,
        contact_info TEXT,
        contact_hash TEXT,
        status TEXT NOT NULL DEFAULT 'registered',
        remark TEXT,
        create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE UNIQUE INDEX uk_event_user ON event_registration(event_id, user_id)",
    "CREATE UNIQUE INDEX uk_event_contact_hash ON event_registration(event_id, contact_hash)",
    LEAD_SCHEMA[0],  # Use the full CRM lead row returned by internal registration.
]


@pytest.fixture(autouse=True)
def event_schema(db_engine):
    with db_engine.begin() as conn:
        for statement in _SCHEMA:
            conn.exec_driver_sql(statement)
        # 共享 conftest 的 sys_user 只建了最小列；学生报名需要账号联系方式。
        conn.exec_driver_sql("ALTER TABLE sys_user ADD COLUMN contact_info TEXT")


def make_event(db, *, organizer_id=None, name="留学开放日", status="upcoming",
               start_time=None, end_time=None, max_participants=None,
               current_participants=0, event_type="offline",
               checkin_code=None, checkin_enabled=0) -> int:
    start = start_time or (datetime.now() + timedelta(days=3)).replace(microsecond=0)
    end = end_time if end_time is not None else start + timedelta(hours=2)
    now = datetime.now().replace(microsecond=0)
    result = db.execute(text("""
        INSERT INTO event_lecture
            (event_name, event_type, start_time, end_time, max_participants,
             current_participants, organizer_id, status, checkin_code,
             checkin_enabled, create_time, update_time)
        VALUES (:name, :event_type, :start, :end, :max_participants,
                :current, :organizer_id, :status, :checkin_code,
                :checkin_enabled, :now, :now)
    """), {"name": name, "event_type": event_type, "start": start, "end": end,
           "max_participants": max_participants, "current": current_participants,
           "organizer_id": organizer_id, "status": status,
           "checkin_code": checkin_code, "checkin_enabled": checkin_enabled, "now": now})
    db.commit()
    return int(result.lastrowid)
