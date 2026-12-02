from sqlalchemy import select

from app.modules.audit.models import audit_change, audit_log
from tests.deadline_template.helpers import (
    create_template,
    login,
    make_member,
    template_payload,
)


def latest_audit(engine, operation_id):
    with engine.connect() as conn:
        row = conn.execute(
            select(audit_log)
            .where(audit_log.c.operation_id == operation_id)
            .order_by(audit_log.c.id.desc())
            .limit(1)
        ).mappings().one()
        changes = conn.execute(
            select(audit_change)
            .where(audit_change.c.audit_id == row["id"])
            .order_by(audit_change.c.id)
        ).mappings().all()
        return row, changes


def test_template_crud_permissions(client, db, db_engine):
    admin = make_member(db, role="admin")
    creator = make_member(db, role="employee")
    other = make_member(db, role="employee")
    leader = make_member(db, role="team_leader")
    student = make_member(db, role="student")

    admin_h = login(client, admin)
    creator_h = login(client, creator)
    other_h = login(client, other)
    leader_h = login(client, leader)
    student_h = login(client, student)

    created = create_template(client, creator_h)
    assert created.status_code == 201, created.text
    template = created.json()
    assert template["name"] == "新加坡本科入学节点"
    assert template["creator_id"] == creator.id
    assert template["status"] == "active"
    assert [item["title"] for item in template["items"]] == ["提交网申", "签证材料", "开学报到"]
    assert template["items"][0]["offset_days"] == -30
    assert template["items"][0]["sort_order"] == 0

    for headers in (admin_h, other_h, leader_h):
        listing = client.get("/api/v1/deadline-templates", headers=headers)
        assert listing.status_code == 200
        assert [item["id"] for item in listing.json()["items"]] == [template["id"]]
    assert client.get("/api/v1/deadline-templates", headers=student_h).status_code == 403
    assert client.get(f"/api/v1/deadline-templates/{template['id']}", headers=student_h).status_code == 403

    denied = client.patch(
        f"/api/v1/deadline-templates/{template['id']}",
        headers=other_h,
        json={"name": "改名"},
    )
    assert denied.status_code == 403 and denied.json()["code"] == "FORBIDDEN"
    assert client.delete(
        f"/api/v1/deadline-templates/{template['id']}",
        headers=other_h,
    ).status_code == 403

    updated = client.patch(
        f"/api/v1/deadline-templates/{template['id']}",
        headers=creator_h,
        json={
            "name": "新加坡本科入学节点（改）",
            "items": [
                {"title": "选课", "deadline_type": "other", "offset_days": 7},
                {"title": "体检", "deadline_type": "visa", "offset_days": -14,
                 "reminder_days": [3, 1]},
            ],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "新加坡本科入学节点（改）"
    assert [item["title"] for item in updated.json()["items"]] == ["选课", "体检"]
    assert updated.json()["items"][1]["offset_days"] == -14

    admin_updated = client.patch(
        f"/api/v1/deadline-templates/{template['id']}",
        headers=admin_h,
        json={"country": "英国"},
    )
    assert admin_updated.status_code == 200
    assert admin_updated.json()["country"] == "英国"

    assert client.delete(
        f"/api/v1/deadline-templates/{template['id']}",
        headers=creator_h,
    ).status_code == 204
    assert client.get("/api/v1/deadline-templates", headers=admin_h).json()["items"] == []
    assert client.get(
        f"/api/v1/deadline-templates/{template['id']}",
        headers=admin_h,
    ).status_code == 404

    assert create_template(client, student_h).status_code == 403
    assert client.post(
        "/api/v1/deadline-templates/extract",
        headers=student_h,
        files={"file": ("a.pdf", b"x")},
    ).status_code == 403


def test_manual_create_validation_and_audit(client, db, db_engine):
    employee = make_member(db, role="employee")
    headers = login(client, employee)

    assert client.post("/api/v1/deadline-templates", headers=headers, json={
        "name": "空模板", "items": [],
    }).status_code == 400
    assert client.post("/api/v1/deadline-templates", headers=headers, json={
        "name": "模板", "items": [{"title": "   "}],
    }).status_code == 400
    assert client.post("/api/v1/deadline-templates", headers=headers, json={
        "name": "模板",
        "items": [{"title": "节点", "offset_days": 4000}],
    }).status_code == 400

    assert create_template(client, headers).status_code == 201
    _, changes = latest_audit(db_engine, "createDeadlineTemplate")
    objects = {change["object_type"] for change in changes}
    assert "deadline_template" in objects
    assert "deadline_template_item" in objects


def test_template_not_found(client, db):
    headers = login(client, make_member(db, role="employee"))
    assert client.get("/api/v1/deadline-templates/99999", headers=headers).status_code == 404
    assert client.patch(
        "/api/v1/deadline-templates/99999",
        headers=headers,
        json={"name": "x"},
    ).status_code == 404
    assert client.delete("/api/v1/deadline-templates/99999", headers=headers).status_code == 404
