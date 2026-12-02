import pytest
from sqlalchemy import text

from tests.event.conftest import make_event
from tests.internal.conftest import service_headers

EVENTS = "/api/v1/internal/ai/events"
REGISTER = "/api/v1/internal/ai/registrations"
VISITOR = {"customer_name": "访客", "contact_info": "138 0000-0001"}


@pytest.mark.parametrize("method,path,body", [("GET", EVENTS, None), ("POST", REGISTER, {**VISITOR, "event_id": 1})])
def test_event_tools_require_token(client, method, path, body):
    assert client.request(method, path, json=body).status_code == 401


def test_event_list_filter_and_total(client, db, service_headers):
    ended = make_event(db, status="ended")
    for _ in range(50):
        make_event(db)
    all_events = client.get(EVENTS, headers=service_headers)
    assert all_events.status_code == 200
    page = all_events.json()
    assert (page["page"], page["page_size"], page["total"], len(page["items"])) == (1, 50, 51, 50)
    filtered = client.get(EVENTS, headers=service_headers, params={"status": "ended"}).json()
    assert filtered["total"] == 1 and filtered["items"][0]["id"] == ended


def test_registration_creates_and_reuses_lead(client, db, employee, service_headers):
    event_id = make_event(db, organizer_id=employee.id, max_participants=1)
    body = {**VISITOR, "event_id": event_id, "chat_session_id": "session-one"}
    saved = client.post(REGISTER, headers=service_headers, json=body)
    assert saved.status_code == 201, saved.text
    registration, lead = saved.json()["registration"], saved.json()["lead"]
    assert registration["event_id"] == event_id and registration["status"] == "registered"
    assert registration["remark"] == "Dify 会话 session-one"
    assert lead["source_channel"] == "event" and lead.get("owner_employee_id") is None
    repeat = client.post(REGISTER, headers=service_headers, json={**body, "contact_info": "13800000001"})
    assert repeat.status_code == 409 and repeat.json()["code"] == "ALREADY_REGISTERED"
    full = client.post(REGISTER, headers=service_headers, json={**body, "contact_info": "13900000002"})
    assert full.status_code == 409 and full.json()["code"] == "EVENT_FULL"
    assert db.scalar(text("SELECT COUNT(*) FROM event_registration")) == 1
    assert db.scalar(text("SELECT current_participants FROM event_lecture")) == 1
    second = make_event(db, organizer_id=employee.id)
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    existing = client.post(REGISTER, headers=headers, json={**body, "event_id": second})
    assert existing.status_code == 201 and existing.json()["lead"]["id"] == lead["id"]
    assert existing.json()["registration"].get("user_id") is None
    assert db.scalar(text("SELECT COUNT(*) FROM crm_lead")) == 1


@pytest.mark.parametrize("status", ["ended", "cancelled"])
def test_closed_registration_has_no_side_effects(client, db, service_headers, status):
    event_id = make_event(db, status=status)
    result = client.post(REGISTER, headers=service_headers, json={**VISITOR, "event_id": event_id})
    assert result.status_code == 409 and result.json()["code"] == "EVENT_CLOSED"
    assert db.scalar(text("SELECT COUNT(*) FROM crm_lead")) == 0
    assert db.scalar(text("SELECT COUNT(*) FROM event_registration")) == 0
