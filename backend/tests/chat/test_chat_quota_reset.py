from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.dialects import mysql
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.modules.audit.models import audit_change, audit_log
from app.modules.auth.schemas import CurrentUser
from app.modules.chat import repository, service
from tests.chat.conftest import add_user, chat_token

INIT = "/api/v1/internal/ai/chat/init"
LOG = "/api/v1/internal/ai/chat/log"
IMPACT = "/api/v1/admin/chat/limits/impact"
RESET = "/api/v1/admin/chat/limits/reset-all"


def _as_user(client, *, user_id: int, role_code: str, user_type: str):
    user = CurrentUser(
        id=user_id,
        username=role_code,
        real_name=role_code,
        user_type=user_type,
        role_code=role_code,
    )
    client.app.dependency_overrides[get_current_user] = lambda: user
    return user


def _log_user_message(client, headers, session_id: str, content: str):
    response = client.post(
        LOG,
        json={"session_id": session_id, "role": "user", "content": content},
        headers=headers,
    )
    assert response.status_code == 204


def _student_session(client, db, headers, user_id: int, conversation_id: str):
    add_user(db, user_id=user_id, user_type="student", real_name=f"学生{user_id}")
    response = client.post(
        INIT,
        json={
            "channel": "student",
            "user_token": chat_token(user_id),
            "dify_conversation_id": conversation_id,
        },
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["session_id"]


def _staff_session(client, db, headers, user_id: int, conversation_id: str):
    user_type = "admin" if user_id == 11 else "employee"
    add_user(
        db,
        user_id=user_id,
        user_type=user_type,
        real_name=f"员工{user_id}",
    )
    response = client.post(
        INIT,
        json={
            "channel": "employee",
            "user_token": chat_token(user_id),
            "dify_conversation_id": conversation_id,
        },
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["session_id"]


def _visitor_session(client, headers, conversation_id: str):
    response = client.post(
        INIT,
        json={
            "channel": "site",
            "visitor_key": "browser-a",
            "dify_conversation_id": conversation_id,
        },
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["session_id"]


def test_impact_and_reset_are_grouped_and_audited(client, db, headers):
    student_a = _student_session(client, db, headers, 1, "student-a")
    student_b = _student_session(client, db, headers, 2, "student-b")
    employee = _staff_session(client, db, headers, 10, "employee-a")
    admin = _staff_session(client, db, headers, 11, "admin-a")
    visitor = _visitor_session(client, headers, "visitor-a")

    for session_id in (student_a, student_b, employee, admin, visitor):
        _log_user_message(client, headers, session_id, "消耗一条额度")

    db.execute(
        insert(repository.chat_daily_usage).values(
            identity_type="user",
            identity_key="99",
            channel="student",
            quota_date=(service._now().date() - timedelta(days=1)),
            messages_used=5,
            create_time=datetime(2026, 12, 1, 10, 0, 0),
            update_time=datetime(2026, 12, 1, 10, 0, 0),
        )
    )
    db.commit()

    actor = _as_user(
        client,
        user_id=900,
        role_code="admin",
        user_type="admin",
    )
    impact = client.get(IMPACT, headers=headers)

    assert impact.status_code == 200
    by_group = {item["group"]: item for item in impact.json()["groups"]}
    assert by_group["students"]["affected_accounts"] == 2
    assert by_group["students"]["reset_windows"] == 2
    assert by_group["staff"]["affected_accounts"] == 2
    assert by_group["visitors"]["affected_accounts"] == 1

    messages_before = len(
        db.execute(select(repository.chat_message)).all()
    )
    reset = client.post(
        RESET,
        json={
            "scope": "today",
            "group": "students",
            "reason": "演示现场统一重置",
        },
        headers=headers,
    )

    assert reset.status_code == 200
    assert reset.json()["affected_accounts"] == 2
    assert reset.json()["reset_windows"] == 2
    assert reset.json()["messages_used_before"] == 2
    assert len(db.execute(select(repository.chat_message)).all()) == messages_before
    assert db.execute(
        select(repository.chat_daily_usage.c.messages_used).where(
            repository.chat_daily_usage.c.channel == "student",
            repository.chat_daily_usage.c.quota_date == reset.json()["quota_date"],
        )
    ).scalars().all() == [0, 0]
    assert db.execute(
        select(repository.chat_daily_usage.c.messages_used).where(
            repository.chat_daily_usage.c.identity_key == "99"
        )
    ).scalar_one() == 5
    audit_row = db.execute(
        select(audit_log)
        .where(audit_log.c.operation_id == "resetAllChatQuotas")
        .order_by(audit_log.c.id.desc())
        .limit(1)
    ).mappings().one()
    assert audit_row["action"] == "reset_all_chat_quota"
    assert audit_row["actor_user_id"] == actor.id
    assert audit_row["object_type"] == "chat_quota_reset"
    changes = db.execute(
        select(audit_change)
        .where(audit_change.c.audit_id == audit_row["id"])
        .order_by(audit_change.c.id)
    ).mappings().all()
    values = {row["field_name"]: row["new_value"] for row in changes}
    assert values["group"] == "students"
    assert values["quota_date"] == reset.json()["quota_date"]
    assert values["affected_accounts"] == 2
    assert values["reset_windows"] == 2
    assert values["messages_used_before"] == 2
    assert values["reset_reason"] == "演示现场统一重置"
    assert values["result"] == "success"

    repeated = client.post(
        RESET,
        json={
            "scope": "today",
            "group": "students",
            "reason": "重复重置不应再次影响账号",
        },
        headers=headers,
    )
    assert repeated.status_code == 200
    assert repeated.json()["affected_accounts"] == 0
    assert repeated.json()["reset_windows"] == 0
    assert repeated.json()["messages_used_before"] == 0


def test_employee_cannot_reset_quotas(client, db, headers):
    _as_user(
        client,
        user_id=901,
        role_code="employee",
        user_type="employee",
    )

    response = client.post(
        RESET,
        json={"scope": "today", "group": "visitors"},
        headers=headers,
    )

    assert response.status_code == 403


def test_reset_staff_includes_admin_usage(client, db, headers):
    admin_session = _staff_session(client, db, headers, 11, "admin-a")
    employee_session = _staff_session(client, db, headers, 10, "employee-a")
    visitor_session = _visitor_session(client, headers, "visitor-a")
    _log_user_message(client, headers, admin_session, "管理员消息")
    _log_user_message(client, headers, employee_session, "员工消息")
    _log_user_message(client, headers, visitor_session, "游客消息")
    _as_user(client, user_id=900, role_code="admin", user_type="admin")

    staff_response = client.post(
        RESET,
        json={"scope": "today", "group": "staff"},
        headers=headers,
    )

    assert staff_response.status_code == 200
    assert staff_response.json()["affected_accounts"] == 2
    assert staff_response.json()["messages_used_before"] == 2
    assert db.execute(
        select(repository.chat_daily_usage.c.messages_used).where(
            repository.chat_daily_usage.c.channel == "site"
        )
    ).scalar_one() == 1

    visitor_response = client.post(
        RESET,
        json={"scope": "today", "group": "visitors"},
        headers=headers,
    )

    assert visitor_response.status_code == 200
    assert visitor_response.json()["affected_accounts"] == 1
    assert visitor_response.json()["messages_used_before"] == 1


def test_concurrent_reservations_do_not_exceed_window_limit(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'quota-concurrency.sqlite'}",
        connect_args={"timeout": 30},
    )
    repository.metadata.create_all(engine)
    now = datetime(2026, 12, 2, 10, 0, 0)

    def reserve():
        with Session(engine) as session:
            result = repository.reserve_user_turn(
                session,
                identity_type="user",
                identity_key="1",
                channel="student",
                quota_date=now.date(),
                conversation_id="conversation-a",
                window_limit=6,
                daily_limit=30,
                now=now,
            )
            if result:
                session.rollback()
            else:
                session.commit()
            return result

    with ThreadPoolExecutor(max_workers=10) as executor:
        results = list(executor.map(lambda _: reserve(), range(10)))

    assert results.count(None) == 6
    assert results.count("window_turns") == 4
    with Session(engine) as session:
        assert session.execute(
            select(repository.chat_window_usage.c.messages_used).where(
                repository.chat_window_usage.c.conversation_id == "conversation-a"
            )
        ).scalar_one() == 6
        assert session.execute(
            select(repository.chat_daily_usage.c.messages_used).where(
                repository.chat_daily_usage.c.identity_key == "1"
            )
        ).scalar_one() == 6


def test_mysql_conversation_upsert_keeps_existing_session(monkeypatch):
    class FakeSession:
        def __init__(self):
            self.statement = None

        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="mysql"))

        def execute(self, statement):
            self.statement = statement

    fake_db = FakeSession()
    monkeypatch.setattr(
        repository,
        "find_session_by_conversation_id",
        lambda db, conversation_id: "existing-session",
    )

    result = repository.create_or_get_conversation_session(
        fake_db,
        session_id="new-session",
        user_id=1,
        channel="student",
        visitor_key=None,
        visitor_name=None,
        conversation_id="conversation-a",
        now=datetime(2026, 12, 2, 10, 0, 0),
    )

    assert result == "existing-session"
    sql = str(fake_db.statement.compile(dialect=mysql.dialect()))
    assert "ON DUPLICATE KEY UPDATE session_id = chat_session.session_id" in sql
