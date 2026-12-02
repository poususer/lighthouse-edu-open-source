from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from app.core import rate_limit
from tests.event.conftest import make_event
from tests.factories import TestAccount, make_user

EVENTS = "/api/v1/events"
REGISTRATIONS = "/api/v1/registrations"
ADMIN_EVENTS = "/api/v1/admin/events"


def login(client, account: TestAccount) -> dict:
    response = client.post("/api/v1/auth/login",
                           json={"username": account.username, "password": account.password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def set_checkin(client, headers: dict, event_id: int, *, enabled: bool = True,
                rotate: bool = False):
    return client.post(f"{ADMIN_EVENTS}/{event_id}/checkin", headers=headers,
                       json={"enabled": enabled, "rotate": rotate})


def ongoing_event(db, **overrides) -> int:
    now = datetime.now().replace(microsecond=0)
    values = {"status": "ongoing", "start_time": now - timedelta(hours=1),
              "end_time": now + timedelta(hours=2)}
    values.update(overrides)
    return make_event(db, **values)


def checkin(client, event_id: int, **body):
    return client.post(f"{EVENTS}/{event_id}/checkin", json=body)


def registration_status(db, registration_id: int) -> str:
    row = db.execute(text("SELECT status FROM event_registration WHERE id = :id"),
                     {"id": registration_id}).mappings().one()
    return row["status"]


@pytest.fixture(autouse=True)
def clear_rate_limit():
    rate_limit.reset()
    yield
    rate_limit.reset()


def test_admin_checkin_state_rotate_and_permissions(client, db, admin, employee):
    event_id = ongoing_event(db)
    headers = login(client, admin)
    employee_headers = login(client, employee)

    forbidden = client.get(f"{ADMIN_EVENTS}/{event_id}/checkin", headers=employee_headers)
    assert forbidden.status_code == 403

    initial = client.get(f"{ADMIN_EVENTS}/{event_id}/checkin", headers=headers)
    assert initial.status_code == 200
    assert initial.json()["enabled"] is False
    assert "code" not in initial.json()

    enabled = set_checkin(client, headers, event_id)
    assert enabled.status_code == 200
    code = enabled.json()["code"]
    assert enabled.json()["enabled"] is True
    assert len(code) >= 16
    assert client.get(f"{ADMIN_EVENTS}/{event_id}/checkin",
                      headers=headers).json()["code"] == code

    rotated = set_checkin(client, headers, event_id, rotate=True).json()
    assert rotated["enabled"] is True and rotated["code"] != code

    disabled = set_checkin(client, headers, event_id, enabled=False).json()
    assert disabled["enabled"] is False and disabled["code"] == rotated["code"]

    missing = client.get(f"{ADMIN_EVENTS}/99999/checkin", headers=headers)
    assert missing.status_code == 404


def test_public_checkin_info(client, db, admin):
    event_id = ongoing_event(db, name="行前说明会")
    headers = login(client, admin)
    url = f"{EVENTS}/{event_id}/checkin"

    bad = client.get(url, params={"code": "wrong-code"})
    assert bad.status_code == 400 and bad.json()["code"] == "INVALID_CHECKIN_CODE"
    assert client.get(url).status_code == 400

    code = set_checkin(client, headers, event_id).json()["code"]
    info = client.get(url, params={"code": code})
    assert info.status_code == 200
    body = info.json()
    assert body["event_name"] == "行前说明会" and body["open"] is True
    assert "reason" not in body

    set_checkin(client, headers, event_id, enabled=False)
    closed = client.get(url, params={"code": code}).json()
    assert closed["open"] is False and closed["reason"] == "签到未开启"


def test_checkin_existing_registration_is_idempotent(client, db, admin):
    event_id = ongoing_event(db)
    headers = login(client, admin)
    code = set_checkin(client, headers, event_id).json()["code"]
    registered = client.post(f"{EVENTS}/{event_id}/registrations",
                             json={"customer_name": "王同学", "contact_info": "138 0000 0001"})
    assert registered.status_code == 201
    registration_id = registered.json()["id"]

    first = checkin(client, event_id, code=code, contact="13800000001")
    assert first.status_code == 200
    assert first.json() == {"registration_id": registration_id, "status": "attended",
                            "already_checked_in": False}
    assert registration_status(db, registration_id) == "attended"

    again = checkin(client, event_id, code=code, contact="138-0000-0001")
    assert again.status_code == 200 and again.json()["already_checked_in"] is True

    state = client.get(f"{ADMIN_EVENTS}/{event_id}/checkin", headers=headers).json()
    assert state["attended_count"] == 1


def test_checkin_matches_login_registration(client, db, admin):
    event_id = ongoing_event(db)
    headers = login(client, admin)
    code = set_checkin(client, headers, event_id).json()["code"]
    student = make_user(db, role="student", contact_info="13611112222")
    student_headers = login(client, student)
    registered = client.post(f"{EVENTS}/{event_id}/registrations", headers=student_headers,
                             json={"customer_name": "李同学", "contact_info": "136 1111 2222"})
    assert registered.status_code == 201

    result = checkin(client, event_id, code=code, contact="13611112222")
    assert result.status_code == 200
    assert result.json()["registration_id"] == registered.json()["id"]


def test_checkin_cancelled_and_onsite_registration(client, db, admin, employee):
    event_id = ongoing_event(db)
    headers = login(client, admin)
    employee_headers = login(client, employee)
    code = set_checkin(client, headers, event_id).json()["code"]
    registered = client.post(f"{EVENTS}/{event_id}/registrations",
                             json={"customer_name": "赵同学", "contact_info": "13500001111"})
    registration_id = registered.json()["id"]
    cancelled = client.patch(f"{REGISTRATIONS}/{registration_id}", headers=employee_headers,
                             json={"status": "cancelled"})
    assert cancelled.status_code == 200

    back = checkin(client, event_id, code=code, contact="13500001111")
    assert back.status_code == 200 and back.json()["already_checked_in"] is False
    assert registration_status(db, registration_id) == "attended"
    participants = db.execute(text("SELECT current_participants FROM event_lecture "
                                   "WHERE id = :id"), {"id": event_id}).scalar_one()
    assert participants == 1

    missing = checkin(client, event_id, code=code, contact="13900000000")
    assert missing.status_code == 404
    assert missing.json()["code"] == "REGISTRATION_NOT_FOUND"

    onsite = checkin(client, event_id, code=code, contact="13900000000",
                     customer_name="现场访客")
    assert onsite.status_code == 200 and onsite.json()["already_checked_in"] is False
    new_id = onsite.json()["registration_id"]
    assert registration_status(db, new_id) == "attended"
    lead = db.execute(text("SELECT source_channel FROM crm_lead "
                           "WHERE contact_normalized = :contact"),
                      {"contact": "13900000000"}).mappings().one()
    assert lead["source_channel"] == "event"


def test_cancelled_registration_checkin_rejects_when_event_is_full(
        client, db, admin, employee):
    event_id = ongoing_event(db, max_participants=1)
    headers = login(client, admin)
    employee_headers = login(client, employee)
    code = set_checkin(client, headers, event_id).json()["code"]

    first = client.post(f"{EVENTS}/{event_id}/registrations",
                        json={"customer_name": "孙同学", "contact_info": "13500002222"})
    first_id = first.json()["id"]
    cancelled = client.patch(f"{REGISTRATIONS}/{first_id}", headers=employee_headers,
                             json={"status": "cancelled"})
    assert cancelled.status_code == 200

    replacement = client.post(f"{EVENTS}/{event_id}/registrations",
                              json={"customer_name": "周同学",
                                    "contact_info": "13500003333"})
    assert replacement.status_code == 201

    rejected = checkin(client, event_id, code=code, contact="13500002222")
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "EVENT_FULL"
    assert registration_status(db, first_id) == "cancelled"
    participants = db.execute(text("SELECT current_participants FROM event_lecture "
                                   "WHERE id = :id"), {"id": event_id}).scalar_one()
    assert participants == 1


def test_checkin_closed_reasons_and_bad_code(client, db, admin):
    headers = login(client, admin)
    now = datetime.now().replace(microsecond=0)

    upcoming_id = make_event(db, status="upcoming", start_time=now + timedelta(days=3))
    upcoming_code = set_checkin(client, headers, upcoming_id).json()["code"]
    early = checkin(client, upcoming_id, code=upcoming_code, contact="13700000001")
    assert early.status_code == 403
    assert early.json()["code"] == "CHECKIN_CLOSED"
    assert early.json()["details"]["reason"] == "签到尚未开始"

    bad_code = checkin(client, upcoming_id, code="not-the-code", contact="13700000001")
    assert bad_code.status_code == 400
    assert bad_code.json()["code"] == "INVALID_CHECKIN_CODE"

    ended_id = ongoing_event(db, status="ended", start_time=now - timedelta(days=2),
                             end_time=now - timedelta(days=2) + timedelta(hours=2))
    ended_code = set_checkin(client, headers, ended_id).json()["code"]
    ended = checkin(client, ended_id, code=ended_code, contact="13700000002")
    assert ended.status_code == 403 and ended.json()["details"]["reason"] == "活动已结束"

    disabled_id = ongoing_event(db)
    disabled_code = set_checkin(client, headers, disabled_id).json()["code"]
    set_checkin(client, headers, disabled_id, enabled=False)
    disabled = checkin(client, disabled_id, code=disabled_code, contact="13700000003")
    assert disabled.status_code == 403 and disabled.json()["details"]["reason"] == "签到未开启"

    assert checkin(client, 99999, code="anything", contact="13700000004").status_code == 404


def test_checkin_rate_limits(client, db, admin):
    event_id = ongoing_event(db)
    headers = login(client, admin)
    code = set_checkin(client, headers, event_id).json()["code"]

    for _ in range(3):
        assert checkin(client, event_id, code=code, contact="13700000009",
                       customer_name="同样的联系方式").status_code == 200
    blocked = checkin(client, event_id, code=code, contact="13700000009")
    assert blocked.status_code == 429 and blocked.json()["code"] == "RATE_LIMITED"


def test_checkin_ip_rate_limit(client):
    for index in range(10):
        response = checkin(client, 99999, code="anything", contact=f"1380000{index:04d}")
        assert response.status_code == 404
    blocked = checkin(client, 99999, code="anything", contact="13899999999")
    assert blocked.status_code == 429 and blocked.json()["code"] == "RATE_LIMITED"
