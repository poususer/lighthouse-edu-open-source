from datetime import datetime, timedelta, timezone

from app.modules.chat import service
from tests.chat.conftest import add_user, chat_token

INIT = "/api/v1/internal/ai/chat/init"
LOG = "/api/v1/internal/ai/chat/log"


def test_now_uses_shanghai_time():
    before = datetime.now(timezone.utc).replace(tzinfo=None)
    now = service._now()
    after = datetime.now(timezone.utc).replace(tzinfo=None)

    assert timedelta(hours=7, minutes=59) < now - before < timedelta(hours=8, minutes=1)
    assert timedelta(hours=7, minutes=59) < now - after < timedelta(hours=8, minutes=1)


def test_usage_totals_sessions_messages_and_reported_tokens(client, db, headers, monkeypatch):
    fixed = datetime(2026, 11, 30, 10, 0, 0)
    monkeypatch.setattr(service, "_now", lambda: fixed)
    add_user(db, user_id=8, user_type="student", real_name="用量测试")
    response = client.post(
        INIT,
        json={"channel": "student", "user_token": chat_token(8)},
        headers=headers,
    )
    session_id = response.json()["session_id"]
    client.post(
        LOG,
        json={
            "session_id": session_id,
            "role": "user",
            "content": "你好",
            "tokens_used": 10,
        },
        headers=headers,
    )
    client.post(
        LOG,
        json={
            "session_id": session_id,
            "role": "assistant",
            "content": "你好，有什么可以帮你？",
            "tokens_used": 20,
        },
        headers=headers,
    )

    usage = service.chat_usage(db, fixed.date())

    assert usage.sessions == 1
    assert usage.messages == 2
    assert usage.tokens_used == 30
