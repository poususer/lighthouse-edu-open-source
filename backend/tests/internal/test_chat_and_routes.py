from uuid import UUID

from app.main import app
from tests.chat.conftest import add_user, chat_token, client, db, headers


def test_chat_session_uuid_and_reuse(client, db, headers):
    add_user(db, user_id=8, user_type="student")
    payload = {"channel": "student", "user_token": chat_token(8)}
    path = "/api/v1/internal/ai/chat/init"
    first = client.post(path, headers=headers, json=payload)
    second = client.post(path, headers=headers, json=payload)
    assert first.status_code == second.status_code == 200
    session_id = first.json()["session_id"]
    assert UUID(session_id).version == 4 and second.json()["session_id"] == session_id


def test_internal_operation_ids():
    paths = app.openapi()["paths"]
    for method, path, operation in [
        ("post", "chat/init", "aiChatInit"), ("post", "chat/log", "aiChatLog"),
        ("post", "leads/upsert", "aiUpsertLead"), ("get", "leads/search", "aiSearchLeads"),
        ("post", "follow-ups", "aiAddFollowUp"), ("post", "daily-reports", "aiCreateDailyReport"),
        ("get", "todos", "aiListTodos"),
    ]:
        assert paths[f"/api/v1/internal/ai/{path}"][method]["operationId"] == operation
