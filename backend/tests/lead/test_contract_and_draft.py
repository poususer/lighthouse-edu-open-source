import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.modules.file.repository import files
from app.modules.lead import ai, repository
from app.modules.todo.repository import todo_item
from tests.lead.conftest import login, make_lead, make_staff

PREFIX = "/api/v1/leads"


@pytest.fixture(autouse=True)
def contract_schema(db_engine, tmp_path, monkeypatch):
    repository.crm_lead_contract.create(db_engine)
    files.metadata.create_all(db_engine)
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()


def upload(client, account) -> str:
    response = client.post(
        "/api/v1/files", headers=login(client, account),
        files={"file": ("合同.pdf", b"%PDF-1.4 demo", "application/pdf")},
    )
    assert response.status_code == 201
    return response.json()["file_id"]


def make_contract(client, account, lead_id: int, **body) -> dict:
    response = client.post(f"{PREFIX}/{lead_id}/contracts", headers=login(client, account),
                           json={"file_id": body.pop("file_id"), **body})
    assert response.status_code == 201, response.text
    return response.json()


def status(db, lead_id: int) -> str:
    return db.execute(text("SELECT status FROM crm_lead WHERE id = :id"),
                      {"id": lead_id}).scalar_one()


def test_ai_pass_signs_lead(client, db, monkeypatch):
    employee = make_staff(db)
    lead_id = make_lead(db, employee.id, status="qualified")
    file_id = upload(client, employee)
    monkeypatch.setattr(ai, "review_contract", lambda path, uid: {
        "state": "passed", "pass": True, "issues": [],
        "key_facts": {"party_a": "学生", "party_b": "机构"}, "raw": "{}",
    })

    item = make_contract(client, employee, lead_id, file_id=file_id)
    assert item["status"] == "auto_approved" and item["ai_state"] == "passed"
    assert item["file_id"] == file_id
    assert status(db, lead_id) == "signed"
    assert client.get(f"{PREFIX}/{lead_id}", headers=login(client, employee)).json()["status"] == "signed"
    records = client.get(f"{PREFIX}/{lead_id}/contracts", headers=login(client, employee)).json()
    assert len(records["items"]) == 1


def test_ai_fail_keeps_status_creates_todo_and_review_flow(client, db, monkeypatch):
    employee = make_staff(db)
    manager = make_staff(db, role="manager", department="教务")
    lead_id = make_lead(db, employee.id, status="contacting")
    monkeypatch.setattr(ai, "review_contract", lambda path, uid: {
        "state": "failed", "pass": False, "issues": ["缺少双方签字", "未看到服务期"],
        "key_facts": {}, "raw": "{}",
    })

    item = make_contract(client, employee, lead_id, file_id=upload(client, employee))
    assert item["status"] == "pending" and item["ai_state"] == "failed"
    assert item["ai_issues"] == ["缺少双方签字", "未看到服务期"]
    assert status(db, lead_id) == "contacting"
    todo = db.execute(select(todo_item).where(todo_item.c.assignee_id == manager.id)).mappings().one()
    assert todo["related_type"] == "lead" and todo["related_id"] == lead_id
    assert "缺少双方签字" in todo["description"]

    headers = login(client, manager)
    rejected = client.post(f"{PREFIX}/{lead_id}/contracts/{item['id']}/review", headers=headers,
                           json={"decision": "reject", "comment": "请补充签字页"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert status(db, lead_id) == "contacting"

    second = make_contract(client, employee, lead_id, file_id=upload(client, employee))
    assert second["id"] != item["id"]
    approved = client.post(f"{PREFIX}/{lead_id}/contracts/{second['id']}/review", headers=headers,
                           json={"decision": "approve"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert approved.json()["reviewer_id"] == manager.id
    assert status(db, lead_id) == "signed"
    records = client.get(f"{PREFIX}/{lead_id}/contracts", headers=headers).json()["items"]
    assert [row["status"] for row in records] == ["approved", "rejected"]


def test_ai_unavailable_goes_manual(client, db, monkeypatch):
    employee = make_staff(db)
    lead_id = make_lead(db, employee.id, status="qualified")
    marker = ai.AiUnavailable()

    def unavailable(path, uid):
        raise marker

    monkeypatch.setattr(ai, "review_contract", unavailable)
    item = make_contract(client, employee, lead_id, file_id=upload(client, employee))
    assert item["status"] == "pending" and item["ai_state"] == "unavailable"
    assert item["ai_issues"] == ["AI 未能完成合同审核，请人工复核"]
    assert status(db, lead_id) == "qualified"


def test_pending_contract_queue_and_approve(client, db, monkeypatch):
    employee = make_staff(db, department="教务")
    same_manager = make_staff(db, role="manager", department="教务")
    other_manager = make_staff(db, role="manager", department="市场")
    admin = make_staff(db, role="admin", department="")
    leader = make_staff(db, role="team_leader", department="教务")
    lead_id = make_lead(db, employee.id, status="contacting", customer_name="王同学")
    monkeypatch.setattr(ai, "review_contract", lambda path, uid: {
        "state": "failed", "pass": False, "issues": ["缺签字"],
        "key_facts": {}, "raw": "{}",
    })
    item = make_contract(client, employee, lead_id, file_id=upload(client, employee))

    def pending(account):
        response = client.get("/api/v1/contracts/pending", headers=login(client, account))
        assert response.status_code == 200, response.text
        return response.json()["items"]

    queue = pending(same_manager)
    assert [c["id"] for c in queue] == [item["id"]]
    assert queue[0]["customer_name"] == "王同学"
    assert [c["id"] for c in pending(admin)] == [item["id"]]
    assert [c["id"] for c in pending(other_manager)] == [item["id"]]
    assert [c["id"] for c in pending(employee)] == [item["id"]]
    assert [c["id"] for c in pending(leader)] == [item["id"]]

    approved = client.post(
        f"{PREFIX}/{lead_id}/contracts/{item['id']}/review",
        headers=login(client, same_manager), json={"decision": "approve"},
    )
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert pending(same_manager) == []


def test_list_leads_pending_contract_and_student_filters(client, db, monkeypatch):
    employee = make_staff(db)
    pending_lead = make_lead(db, employee.id, status="contacting")
    signed_open = make_lead(db, employee.id, status="signed")
    signed_done = make_lead(db, employee.id, status="signed", student_id=999999)
    monkeypatch.setattr(ai, "review_contract", lambda path, uid: {
        "state": "failed", "pass": False, "issues": ["待补"], "key_facts": {}, "raw": "{}",
    })
    make_contract(client, employee, pending_lead, file_id=upload(client, employee))

    def ids(**params):
        response = client.get(PREFIX, headers=login(client, employee), params=params)
        assert response.status_code == 200, response.text
        return sorted(item["id"] for item in response.json()["items"])

    assert ids(has_pending_contract=True) == [pending_lead]
    assert pending_lead not in ids(has_pending_contract=False)
    assert ids(has_student=True) == [signed_done]
    assert signed_open in ids(has_student=False) and signed_done not in ids(has_student=False)


def test_contract_permissions(client, db):
    employee = make_staff(db, department="教务")
    colleague = make_staff(db, department="教务")
    same_dept_manager = make_staff(db, role="manager", department="教务")
    other_manager = make_staff(db, role="manager", department="市场")
    lead_id = make_lead(db, employee.id, status="qualified")
    file_id = upload(client, employee)

    assert client.post(f"{PREFIX}/{lead_id}/contracts", headers=login(client, colleague),
                       json={"file_id": file_id}).status_code == 403
    assert client.get(f"{PREFIX}/{lead_id}/contracts", headers=login(client, other_manager)).status_code == 403
    assert client.get(f"/api/v1/files/{file_id}", headers=login(client, other_manager)).status_code == 403
    assert client.get(f"/api/v1/files/{file_id}", headers=login(client, same_dept_manager)).status_code == 200


def test_review_any_staff_and_reject_comment(client, db, monkeypatch):
    employee = make_staff(db, department="教务")
    colleague = make_staff(db, department="市场")
    leader = make_staff(db, role="team_leader", department="教务")
    lead_id = make_lead(db, employee.id, status="contacting")
    monkeypatch.setattr(ai, "review_contract", lambda path, uid: {
        "state": "failed", "pass": False, "issues": ["不清晰"], "key_facts": {}, "raw": "{}",
    })
    item = make_contract(client, employee, lead_id, file_id=upload(client, employee))
    url = f"{PREFIX}/{lead_id}/contracts/{item['id']}/review"

    assert client.post(url, headers=login(client, employee),
                       json={"decision": "reject"}).status_code == 400
    rejected = client.post(url, headers=login(client, colleague),
                           json={"decision": "reject", "comment": "请说明"})
    assert rejected.status_code == 200 and rejected.json()["reviewer_id"] == colleague.id

    second = make_contract(client, employee, lead_id, file_id=upload(client, employee))
    approved = client.post(f"{PREFIX}/{lead_id}/contracts/{second['id']}/review",
                           headers=login(client, leader), json={"decision": "approve"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert approved.json()["reviewer_id"] == leader.id


def test_student_draft_returns_suggestions(client, db, monkeypatch):
    employee = make_staff(db)
    lead_id = make_lead(db, employee.id, status="signed")
    captured = {}

    def draft(uid, lead, follow_ups, teachers):
        captured["lead"] = lead
        captured["teachers"] = teachers
        return {
            "school": "南洋理工", "major": "计算机", "grade": "大一",
            "enroll_date": None, "abroad_country": "新加坡",
            "class_teacher_id": teachers[0]["id"], "username": "stu001",
            "basis": {"school": "取自研判结果的推荐项目"},
        }

    monkeypatch.setattr(ai, "draft_student", draft)
    response = client.post(f"{PREFIX}/{lead_id}/student-draft", headers=login(client, employee))
    assert response.status_code == 200
    body = response.json()
    assert body["school"] == "南洋理工" and body["basis"]["school"] == "取自研判结果的推荐项目"
    assert body["class_teacher_id"] == captured["teachers"][0]["id"]

    monkeypatch.setattr(ai, "draft_student", lambda *args: (_ for _ in ()).throw(ai.AiUnavailable()))
    assert client.post(f"{PREFIX}/{lead_id}/student-draft",
                       headers=login(client, employee)).status_code == 503


def test_draft_requires_signed_lead(client, db):
    employee = make_staff(db)
    lead_id = make_lead(db, employee.id, status="contacting")
    assert client.post(f"{PREFIX}/{lead_id}/student-draft",
                       headers=login(client, employee)).status_code == 409
