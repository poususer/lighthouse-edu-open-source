from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.modules.notification import repository, service
from tests.factories import make_user

NOTIFICATIONS = "/api/v1/notifications"
SHANGHAI = timezone(timedelta(hours=8))


def bearer(client, account):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": account.username, "password": account.password},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_notification(
    db_engine,
    monkeypatch,
    user_id: int,
    *,
    title: str = "请假已批准",
    content: str = "你的请假申请已通过审批",
    notification_type: str = service.LEAVE_DECIDED,
    related_type: str | None = "leave",
    related_id: int | None = 1,
) -> int:
    monkeypatch.setattr(service, "get_engine", lambda: db_engine)
    return service.notify(user_id, notification_type, title, content, related_type, related_id)


def read_row(db, notification_id: int):
    return db.execute(
        select(repository.notification_log).where(repository.notification_log.c.id == notification_id)
    ).mappings().one()


def test_notify_writes_system_sent_notification(db, db_engine, monkeypatch):
    user = make_user(db, role="employee")

    notification_id = make_notification(
        db_engine, monkeypatch, user.id, related_type="leave", related_id=7,
    )

    row = read_row(db, notification_id)
    assert row["user_id"] == user.id
    assert row["notification_type"] == service.LEAVE_DECIDED
    assert row["channel"] == "system"
    assert row["status"] == "sent"
    assert row["read_time"] is None
    assert row["related_type"] == "leave"
    assert row["related_id"] == 7


def test_new_notification_has_empty_read_time_and_lists_own_only(
    client, db, db_engine, monkeypatch,
):
    me = make_user(db, role="employee")
    other = make_user(db, role="student")
    first = make_notification(db_engine, monkeypatch, me.id, title="第一条")
    second = make_notification(db_engine, monkeypatch, me.id, title="第二条")
    make_notification(db_engine, monkeypatch, other.id, title="别人的")

    response = client.get(NOTIFICATIONS, headers=bearer(client, me))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["page"] == 1
    assert body["page_size"] == 20
    assert [item["id"] for item in body["items"]] == [second, first]
    assert all(item["read_time"] is None for item in body["items"])


def test_read_notification_marks_read_and_unread_filter(
    client, db, db_engine, monkeypatch,
):
    user = make_user(db, role="employee")
    read_id = make_notification(db_engine, monkeypatch, user.id, title="已读")
    unread_id = make_notification(db_engine, monkeypatch, user.id, title="未读")
    headers = bearer(client, user)

    response = client.patch(f"{NOTIFICATIONS}/{read_id}/read", headers=headers)

    assert response.status_code == 200
    assert response.json()["read_time"] is not None
    assert read_row(db, read_id)["read_time"] is not None

    unread = client.get(NOTIFICATIONS, params={"unread_only": "true"}, headers=headers)
    assert unread.status_code == 200
    assert [item["id"] for item in unread.json()["items"]] == [unread_id]
    assert unread.json()["total"] == 1


def test_read_notification_is_idempotent(client, db, db_engine, monkeypatch):
    user = make_user(db, role="employee")
    notification_id = make_notification(db_engine, monkeypatch, user.id)
    headers = bearer(client, user)
    first_read = datetime(2026, 11, 27, 10, 0, 0)
    later = iter([
        first_read,
        datetime(2026, 11, 27, 11, 0, 0),
    ])
    monkeypatch.setattr(service, "_now", lambda: next(later))

    first = client.patch(f"{NOTIFICATIONS}/{notification_id}/read", headers=headers)
    second = client.patch(f"{NOTIFICATIONS}/{notification_id}/read", headers=headers)

    assert first.status_code == second.status_code == 200
    expected = first_read.replace(tzinfo=SHANGHAI).isoformat()
    assert first.json()["read_time"] == expected
    assert second.json()["read_time"] == expected
    assert read_row(db, notification_id)["read_time"] == first_read


def test_cannot_read_another_users_notification(client, db, db_engine, monkeypatch):
    owner = make_user(db, role="employee")
    intruder = make_user(db, role="student")
    notification_id = make_notification(db_engine, monkeypatch, owner.id)

    response = client.patch(
        f"{NOTIFICATIONS}/{notification_id}/read", headers=bearer(client, intruder),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
    assert read_row(db, notification_id)["read_time"] is None


def test_read_unknown_notification_returns_404(client, db):
    user = make_user(db, role="employee")

    response = client.patch(f"{NOTIFICATIONS}/99999/read", headers=bearer(client, user))

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_requires_login(client):
    response = client.get(NOTIFICATIONS)

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_page_size_is_capped_at_200(client, db):
    user = make_user(db, role="employee")

    response = client.get(
        NOTIFICATIONS, params={"page_size": 201}, headers=bearer(client, user),
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_page_two_returns_remaining_items(client, db, db_engine, monkeypatch):
    user = make_user(db, role="employee")
    ids = [
        make_notification(db_engine, monkeypatch, user.id, title=f"通知{i}")
        for i in range(3)
    ]

    response = client.get(
        NOTIFICATIONS,
        params={"page": 2, "page_size": 2},
        headers=bearer(client, user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == [ids[0]]


@pytest.mark.parametrize("title,content", [("长" * 256, "内容"), ("标题", "   ")])
def test_notify_rejects_invalid_title_or_content(title, content):
    with pytest.raises(AppError) as exc:
        service.notify(1, service.LEAVE_DECIDED, title, content)

    assert exc.value.code == "INVALID_REQUEST"
