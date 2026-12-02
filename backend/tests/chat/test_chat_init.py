import hashlib
from datetime import datetime, timedelta

from sqlalchemy import select, update

from app.modules.chat import repository
from tests.chat.conftest import add_role, add_student_profile, add_user, chat_token

INIT = "/api/v1/internal/ai/chat/init"


def test_site_anonymous_creates_session(client, db, headers):
    response = client.post(
        INIT,
        json={
            "channel": "site",
            "visitor_name": "小李",
            "visitor_key": "browser-a",
            "dify_conversation_id": "conversation-a",
        },
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["session_id"]
    assert body["user"] is None
    assert body["context"]["channel"] == "site"
    row = db.execute(
        select(repository.chat_session).where(repository.chat_session.c.session_id == body["session_id"])
    ).first()
    assert row is not None
    assert row.visitor_name == "小李"
    assert row.user_id is None
    assert row.channel == "site"
    assert row.visitor_key == hashlib.sha256(b"browser-a").hexdigest()
    assert row.dify_conversation_id == "conversation-a"
    assert row.user_turn_count == 0


def test_site_anonymous_requires_visitor_key(client, headers):
    response = client.post(INIT, json={"channel": "site"}, headers=headers)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_site_repeat_init_with_same_conversation_reuses_session(client, db, headers):
    payload = {
        "channel": "site",
        "visitor_key": "browser-a",
        "dify_conversation_id": "conversation-a",
    }
    first = client.post(INIT, json=payload, headers=headers)
    second = client.post(INIT, json=payload, headers=headers)

    assert first.status_code == second.status_code == 200
    assert first.json()["session_id"] == second.json()["session_id"]
    assert len(db.execute(select(repository.chat_session)).all()) == 1


def test_same_conversation_reuses_window_after_thirty_minutes(client, db, headers):
    payload = {
        "channel": "site",
        "visitor_key": "browser-a",
        "dify_conversation_id": "conversation-a",
    }
    first = client.post(INIT, json=payload, headers=headers)
    db.execute(
        update(repository.chat_session)
        .where(repository.chat_session.c.session_id == first.json()["session_id"])
        .values(last_message_time=datetime.now() - timedelta(hours=2))
    )
    db.commit()

    second = client.post(INIT, json=payload, headers=headers)

    assert second.status_code == 200
    assert second.json()["session_id"] == first.json()["session_id"]


def test_different_conversation_creates_new_window_without_session_count_limit(
    client, db, headers
):
    sessions = []
    for index in range(8):
        response = client.post(
            INIT,
            json={
                "channel": "site",
                "visitor_key": "browser-a",
                "dify_conversation_id": f"conversation-{index}",
            },
            headers=headers,
        )
        assert response.status_code == 200
        sessions.append(response.json()["session_id"])

    assert len(set(sessions)) == 8
    assert len(db.execute(select(repository.chat_session)).all()) == 8


def test_conversation_id_cannot_be_reused_by_another_identity(client, headers):
    payload = {
        "channel": "site",
        "visitor_key": "browser-a",
        "dify_conversation_id": "conversation-a",
    }
    assert client.post(INIT, json=payload, headers=headers).status_code == 200

    blocked = client.post(
        INIT,
        json={**payload, "visitor_key": "browser-b"},
        headers=headers,
    )

    assert blocked.status_code == 401
    assert blocked.json()["message"] == "聊天会话身份与当前入口不匹配"


def test_student_without_token_is_unauthorized(client, headers):
    response = client.post(INIT, json={"channel": "student"}, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_expired_token_is_unauthorized(client, headers):
    token = chat_token(1, expires_in=timedelta(minutes=-1))

    response = client.post(INIT, json={"channel": "student", "user_token": token}, headers=headers)

    assert response.status_code == 401


def test_token_with_wrong_purpose_is_unauthorized(client, headers):
    token = chat_token(1, purpose="login")

    response = client.post(INIT, json={"channel": "student", "user_token": token}, headers=headers)

    assert response.status_code == 401


def test_student_init_returns_identity_and_profile(client, db, headers):
    add_user(db, user_id=1, user_type="student", real_name="张三")
    add_student_profile(db, student_id=11, user_id=1, student_no="S2026001")

    response = client.post(INIT, json={"channel": "student", "user_token": chat_token(1)}, headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {"id": 1, "real_name": "张三", "user_type": "student"}
    assert body["context"]["student_no"] == "S2026001"
    assert body["context"]["channel"] == "student"


def test_repeat_init_without_conversation_reuses_recent_session(client, db, headers):
    add_user(db, user_id=2, user_type="student", real_name="李四")
    token = chat_token(2)

    first = client.post(INIT, json={"channel": "student", "user_token": token}, headers=headers)
    second = client.post(INIT, json={"channel": "student", "user_token": token}, headers=headers)

    assert first.status_code == second.status_code == 200
    assert first.json()["session_id"] == second.json()["session_id"]


def test_repeat_init_without_conversation_after_window_creates_new_session(
    client, db, headers
):
    add_user(db, user_id=3, user_type="student", real_name="王五")
    token = chat_token(3)
    first = client.post(INIT, json={"channel": "student", "user_token": token}, headers=headers)
    stale = datetime.now() - timedelta(minutes=31)
    db.execute(
        repository.chat_session.update()
        .where(repository.chat_session.c.session_id == first.json()["session_id"])
        .values(last_message_time=stale)
    )
    db.commit()

    second = client.post(INIT, json={"channel": "student", "user_token": token}, headers=headers)

    assert second.json()["session_id"] != first.json()["session_id"]


def test_channel_and_user_type_mismatch_is_unauthorized(client, db, headers):
    add_user(db, user_id=4, user_type="student", real_name="赵六")

    response = client.post(INIT, json={"channel": "employee", "user_token": chat_token(4)}, headers=headers)

    assert response.status_code == 401


def test_disabled_user_is_unauthorized(client, db, headers):
    add_user(db, user_id=5, user_type="employee", real_name="停用员工", status="disabled")

    response = client.post(INIT, json={"channel": "employee", "user_token": chat_token(5)}, headers=headers)

    assert response.status_code == 401


def test_employee_context_contains_role_and_department(client, db, headers):
    add_role(db, role_id=9, role_code="employee", role_name="员工")
    add_user(db, user_id=6, user_type="employee", real_name="孙七", role_id=9, department="新加坡部")

    response = client.post(INIT, json={"channel": "employee", "user_token": chat_token(6)}, headers=headers)

    assert response.status_code == 200
    context = response.json()["context"]
    assert context["role_code"] == "employee"
    assert context["department"] == "新加坡部"


def test_missing_service_token_is_unauthorized(client):
    response = client.post(INIT, json={"channel": "site"})

    assert response.status_code == 401


def test_site_with_invalid_token_is_unauthorized(client, headers):
    response = client.post(INIT, json={"channel": "site", "user_token": "not-a-jwt"}, headers=headers)

    assert response.status_code == 401
