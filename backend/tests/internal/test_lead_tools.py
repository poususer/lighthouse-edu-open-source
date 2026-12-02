import pytest
from sqlalchemy import select

from app.modules.lead.repository import crm_lead
from tests.lead.conftest import _SCHEMA, make_lead, make_staff

BASE = "/api/v1/internal/ai"


@pytest.fixture(autouse=True)
def lead_schema(db_engine, lead_messages):
    with db_engine.begin() as conn:
        for statement in _SCHEMA:
            conn.exec_driver_sql(statement)


def test_visitor_upsert_preserves_fields(client, db, employee, service_headers):
    path = BASE + "/leads/upsert"
    fields = {"background_info": "本科", "source_channel": "event", "chat_session_id": "session-one"}
    first = client.post(path, headers=service_headers, json={"customer_name": "访客", "contact_info": "138 0000-0001", **fields})
    assert first.status_code == 200 and first.json().get("owner_employee_id") is None
    second = client.post(path, headers=service_headers, json={"customer_name": "新姓名", "contact_info": "13800000001"})
    assert second.status_code == 200 and second.json()["id"] == first.json()["id"]
    row = db.execute(select(crm_lead)).mappings().one()
    assert row["customer_name"] == "新姓名"
    for key, expected in fields.items():
        assert row[key] == expected


def test_search_limit_and_follow_up_scope(client, db, employee, service_headers):
    other = make_staff(db)
    hidden = make_lead(db, other.id)
    visible = [make_lead(db, employee.id) for _ in range(51)]
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    result = client.get(BASE + "/leads/search", headers=headers, params={"keyword": "测试", "limit": 99, "status": "new"})
    assert result.status_code == 200
    assert result.json()["total"] == 51 and len(result.json()["items"]) == 50
    assert all(item["owner_employee_id"] == employee.id for item in result.json()["items"])
    body = {"content": "已联系", "next_plan": "回访"}
    denied = client.post(BASE + "/follow-ups", headers=headers, json={**body, "lead_id": hidden})
    assert denied.status_code == 403
    saved = client.post(BASE + "/follow-ups", headers=headers, json={**body, "lead_id": visible[0]})
    assert saved.status_code == 201 and saved.json()["follow_type"] == "other"
    assert saved.json()["employee_id"] == employee.id and saved.json()["next_plan"] == "回访"


def test_disabled_actor_rejected_even_for_visitor_route(client, db, service_headers):
    actor = make_staff(db, status="disabled")
    headers = {**service_headers, "X-Acting-User-Id": str(actor.id)}
    response = client.post(BASE + "/leads/upsert", headers=headers,
                           json={"customer_name": "测试", "contact_info": "13800000001"})
    assert response.status_code == 401 and response.json()["code"] == "UNAUTHORIZED"
