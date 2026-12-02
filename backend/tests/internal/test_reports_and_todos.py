import pytest
from sqlalchemy import select

from app.modules.report.repository import employee_daily_report
from tests.report.conftest import TODAY, _SCHEMA as REPORT_SCHEMA
from tests.todo.conftest import _SCHEMA as TODO_SCHEMA, make_todo

BASE = "/api/v1/internal/ai"
REPORT = {"report_date": TODAY.isoformat(), "raw_content": "原文"}


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/leads/upsert", {"customer_name": "访客", "contact_info": "13800000000"}),
    ("GET", "/leads/search", None),
    ("POST", "/follow-ups", {"lead_id": 1, "content": "已联系"}),
    ("POST", "/daily-reports", REPORT),
    ("GET", "/todos", None),
])
def test_agent_headers(client, service_headers, method, path, body):
    assert client.request(method, BASE + path, json=body).status_code == 401
    if path != "/leads/upsert":
        assert client.request(method, BASE + path, headers=service_headers, json=body).status_code == 401
    for bad_id in ("invalid", "1234567"):
        headers = {**service_headers, "X-Acting-User-Id": bad_id}
        assert client.request(method, BASE + path, headers=headers, json=body).status_code == 401


def test_report_fields_survive_public_save(client, db_engine, db, employee, employee_token, service_headers):
    with db_engine.begin() as conn:
        for statement in REPORT_SCHEMA:
            conn.exec_driver_sql(statement)
    headers = {**service_headers, "X-Acting-User-Id": str(employee.id)}
    structured = {"key_progress": ["完成"], "risks": ["延期"], "next_plan": "跟进"}
    body = {**REPORT, **structured, "content": "整理稿"}
    saved = client.post(BASE + "/daily-reports", headers=headers, json=body)
    assert saved.status_code == 201 and saved.json()["content"] == "整理稿"
    repeated = client.post(BASE + "/daily-reports", headers=headers, json=REPORT)
    assert repeated.status_code == 201 and repeated.json()["id"] == saved.json()["id"]
    public = client.post("/api/v1/daily-reports", headers={"Authorization": f"Bearer {employee_token}"},
                         json={**REPORT, "raw_content": "补充原文"})
    assert public.status_code == 200 and public.json()["content"] == "补充原文"
    row = db.execute(select(employee_daily_report)).mappings().one()
    for field, expected in structured.items():
        assert row[field] == expected and public.json()[field] == expected


def test_admin_todos_pending_first_and_scoped_total(client, db_engine, db, admin, employee, service_headers):
    with db_engine.begin() as conn:
        conn.exec_driver_sql(TODO_SCHEMA)
    pending = make_todo(db, admin.id)
    completed = [make_todo(db, admin.id, status="done") for _ in range(51)]
    make_todo(db, employee.id)
    headers = {**service_headers, "X-Acting-User-Id": str(admin.id)}
    result = client.get(BASE + "/todos", headers=headers)
    assert result.status_code == 200
    page = result.json()
    assert (page["page"], page["page_size"], page["total"]) == (1, 50, 52)
    assert [item["id"] for item in page["items"]] == [pending, *completed[::-1][:49]]
