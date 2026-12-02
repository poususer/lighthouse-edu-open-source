from datetime import datetime

from sqlalchemy import select

from app.core.config import get_settings
from app.modules.chat import repository, service
from tests.chat.conftest import add_user, chat_token

INIT = "/api/v1/internal/ai/chat/init"
LOG = "/api/v1/internal/ai/chat/log"


def _new_session(
    client,
    db,
    headers,
    user_id: int = 1,
    conversation_id: str | None = None,
) -> str:
    add_user(db, user_id=user_id, user_type="student", real_name="张三")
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


def _new_site_session(
    client,
    headers,
    visitor_key: str = "browser-a",
    conversation_id: str = "visitor-conversation",
) -> str:
    response = client.post(
        INIT,
        json={
            "channel": "site",
            "visitor_key": visitor_key,
            "dify_conversation_id": conversation_id,
        },
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["session_id"]


def test_log_writes_message_and_touches_session(client, db, headers):
    session_id = _new_session(client, db, headers)

    response = client.post(
        LOG,
        json={
            "session_id": session_id,
            "role": "user",
            "content": "新加坡有哪些硕士项目？",
            "intent": "course_inquiry",
            "tokens_used": 42,
            "response_time_ms": 800,
        },
        headers=headers,
    )

    assert response.status_code == 204
    message = db.execute(
        select(repository.chat_message).where(repository.chat_message.c.session_id == session_id)
    ).first()
    assert message is not None
    assert message.role == "user"
    assert message.content == "新加坡有哪些硕士项目？"
    assert message.intent == "course_inquiry"
    assert message.tokens_used == 42
    session = db.execute(
        select(repository.chat_session).where(repository.chat_session.c.session_id == session_id)
    ).first()
    assert session.last_message_time is not None


def test_log_accepts_assistant_message(client, db, headers):
    session_id = _new_session(client, db, headers, user_id=2)

    response = client.post(
        LOG,
        json={"session_id": session_id, "role": "assistant", "content": "我帮你查一下。"},
        headers=headers,
    )

    assert response.status_code == 204
    count = len(
        db.execute(
            select(repository.chat_message).where(repository.chat_message.c.session_id == session_id)
        ).all()
    )
    assert count == 1


def test_log_unknown_session_is_noop(client, headers):
    response = client.post(
        LOG,
        json={"session_id": "missing-session", "role": "user", "content": "你好"},
        headers=headers,
    )

    assert response.status_code == 204


def test_log_requires_service_token(client):
    response = client.post(
        LOG,
        json={"session_id": "any", "role": "user", "content": "你好"},
    )

    assert response.status_code == 401


def test_log_rejects_invalid_role(client, db, headers):
    session_id = _new_session(client, db, headers, user_id=3)

    response = client.post(
        LOG,
        json={"session_id": session_id, "role": "tool", "content": "x"},
        headers=headers,
    )

    assert response.status_code == 422


def test_visitor_turn_limit_blocks_before_insert(client, db, headers, monkeypatch):
    monkeypatch.setenv("CHAT_WINDOW_MAX_TURNS", "2")
    get_settings.cache_clear()
    session_id = _new_site_session(client, headers)

    for content in ("第一轮", "第二轮"):
        response = client.post(
            LOG,
            json={"session_id": session_id, "role": "user", "content": content},
            headers=headers,
        )
        assert response.status_code == 204
    assert client.post(
        LOG,
        json={"session_id": session_id, "role": "assistant", "content": "回答"},
        headers=headers,
    ).status_code == 204

    blocked = client.post(
        LOG,
        json={"session_id": session_id, "role": "user", "content": "第三轮"},
        headers=headers,
    )

    assert blocked.status_code == 429
    assert blocked.json()["details"]["reason"] == "window_turns"
    rows = db.execute(
        select(repository.chat_message).where(repository.chat_message.c.session_id == session_id)
    ).all()
    assert [row.role for row in rows] == ["user", "user", "assistant"]
    assert db.execute(
        select(repository.chat_daily_usage.c.messages_used).where(
            repository.chat_daily_usage.c.identity_type == "visitor",
            repository.chat_daily_usage.c.channel == "site",
        )
    ).scalar_one() == 2


def test_student_daily_limit_uses_student_setting(client, db, headers, monkeypatch):
    monkeypatch.setenv("CHAT_STUDENT_DAILY_TURNS", "1")
    get_settings.cache_clear()
    session_id = _new_session(
        client,
        db,
        headers,
        user_id=7,
        conversation_id="student-conversation",
    )

    assert client.post(
        LOG,
        json={"session_id": session_id, "role": "user", "content": "第一轮"},
        headers=headers,
    ).status_code == 204
    blocked = client.post(
        LOG,
        json={"session_id": session_id, "role": "user", "content": "第二轮"},
        headers=headers,
    )

    assert blocked.status_code == 429
    assert blocked.json()["details"]["limit"] == 1
    assert blocked.json()["details"]["reason"] == "daily_turns"


def test_assistant_and_system_messages_do_not_consume_user_quota(
    client, db, headers, monkeypatch
):
    monkeypatch.setenv("CHAT_WINDOW_MAX_TURNS", "1")
    get_settings.cache_clear()
    session_id = _new_site_session(client, headers)

    for role, content in (
        ("assistant", "回答一"),
        ("assistant", "回答二"),
        ("system", "系统消息"),
    ):
        assert client.post(
            LOG,
            json={
                "session_id": session_id,
                "role": role,
                "content": content,
            },
            headers=headers,
        ).status_code == 204

    assert client.post(
        LOG,
        json={"session_id": session_id, "role": "user", "content": "第一轮"},
        headers=headers,
    ).status_code == 204
    blocked = client.post(
        LOG,
        json={"session_id": session_id, "role": "user", "content": "第二轮"},
        headers=headers,
    )

    assert blocked.status_code == 429
    assert blocked.json()["details"]["reason"] == "window_turns"


def test_daily_limit_is_shared_across_conversations(
    client, db, headers, monkeypatch
):
    monkeypatch.setenv("CHAT_VISITOR_DAILY_TURNS", "2")
    get_settings.cache_clear()
    first_session = _new_site_session(
        client, headers, conversation_id="conversation-a"
    )
    for content in ("第一轮", "第二轮"):
        assert client.post(
            LOG,
            json={"session_id": first_session, "role": "user", "content": content},
            headers=headers,
        ).status_code == 204

    second_session = _new_site_session(
        client, headers, conversation_id="conversation-b"
    )
    blocked = client.post(
        LOG,
        json={"session_id": second_session, "role": "user", "content": "第三轮"},
        headers=headers,
    )

    assert blocked.status_code == 429
    assert blocked.json()["details"]["reason"] == "daily_turns"
    assert db.scalar(
        select(repository.chat_window_usage.c.messages_used).where(
            repository.chat_window_usage.c.conversation_id == "conversation-b"
        )
    ) is None


def test_staff_daily_limit_covers_admin_channel(
    client, db, headers, monkeypatch
):
    monkeypatch.setenv("CHAT_STAFF_DAILY_TURNS", "1")
    get_settings.cache_clear()
    add_user(db, user_id=21, user_type="admin", real_name="管理员")
    token = chat_token(21)
    first = client.post(
        INIT,
        json={
            "channel": "employee",
            "user_token": token,
            "dify_conversation_id": "admin-a",
        },
        headers=headers,
    )
    assert first.status_code == 200
    assert client.post(
        LOG,
        json={
            "session_id": first.json()["session_id"],
            "role": "user",
            "content": "第一条",
        },
        headers=headers,
    ).status_code == 204

    second = client.post(
        INIT,
        json={
            "channel": "employee",
            "user_token": token,
            "dify_conversation_id": "admin-b",
        },
        headers=headers,
    )
    assert second.status_code == 200
    blocked = client.post(
        LOG,
        json={
            "session_id": second.json()["session_id"],
            "role": "user",
            "content": "第二条",
        },
        headers=headers,
    )

    assert blocked.status_code == 429
    assert blocked.json()["details"]["reason"] == "daily_turns"
    assert blocked.json()["details"]["limit"] == 1


def test_quota_resets_at_next_shanghai_day(
    client, db, headers, monkeypatch
):
    monkeypatch.setenv("CHAT_STUDENT_DAILY_TURNS", "2")
    get_settings.cache_clear()
    clock = {"now": datetime(2026, 11, 30, 23, 59, 0)}
    monkeypatch.setattr(service, "_now", lambda: clock["now"])
    session_id = _new_session(
        client,
        db,
        headers,
        user_id=9,
        conversation_id="student-conversation",
    )
    for content in ("第一轮", "第二轮"):
        assert client.post(
            LOG,
            json={"session_id": session_id, "role": "user", "content": content},
            headers=headers,
        ).status_code == 204

    clock["now"] = datetime(2026, 12, 1, 0, 0, 0)

    assert client.post(
        LOG,
        json={"session_id": session_id, "role": "user", "content": "次日元旦"},
        headers=headers,
    ).status_code == 204
