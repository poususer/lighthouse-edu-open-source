from sqlalchemy import select, text

from app.modules.audit.models import audit_change, audit_log
from tests.material_template.helpers import (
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
    team_leader = make_member(db, role="team_leader")
    student = make_member(db, role="student")

    admin_h = login(client, admin)
    creator_h = login(client, creator)
    other_h = login(client, other)
    leader_h = login(client, team_leader)
    student_h = login(client, student)

    created = create_template(client, creator_h)
    assert created.status_code == 201, created.text
    template = created.json()
    assert template["name"] == "德国申请材料"
    assert template["creator_id"] == creator.id
    assert template["status"] == "active"
    assert [item["name"] for item in template["items"]] == ["护照首页", "成绩单", "语言证书"]
    assert template["items"][0]["sort_order"] == 0
    assert template["items"][0]["format_hint"] == "PDF，彩色扫描"

    # 全员员工可见；学生不可见。
    for headers in (admin_h, other_h, leader_h):
        listing = client.get("/api/v1/material-templates", headers=headers)
        assert listing.status_code == 200
        assert [item["id"] for item in listing.json()["items"]] == [template["id"]]
    assert client.get("/api/v1/material-templates", headers=student_h).status_code == 403
    assert client.get(f"/api/v1/material-templates/{template['id']}", headers=student_h).status_code == 403

    # 非创建者员工不能改/删。
    denied = client.patch(f"/api/v1/material-templates/{template['id']}", headers=other_h,
                          json={"name": "改名"})
    assert denied.status_code == 403 and denied.json()["code"] == "FORBIDDEN"
    assert client.delete(f"/api/v1/material-templates/{template['id']}", headers=other_h).status_code == 403

    # 创建者可以整体替换条目。
    updated = client.patch(f"/api/v1/material-templates/{template['id']}", headers=creator_h, json={
        "name": "德国申请材料（改）",
        "items": [
            {"name": "简历", "required": True},
            {"name": "动机信", "description": "一页", "required": False, "format_hint": "PDF"},
        ],
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "德国申请材料（改）"
    assert [item["name"] for item in updated.json()["items"]] == ["简历", "动机信"]
    assert updated.json()["items"][1]["description"] == "一页"

    # 管理员可以改别人的模板。
    admin_updated = client.patch(f"/api/v1/material-templates/{template['id']}", headers=admin_h,
                                 json={"country": "新加坡"})
    assert admin_updated.status_code == 200
    assert admin_updated.json()["country"] == "新加坡"
    assert [item["name"] for item in admin_updated.json()["items"]] == ["简历", "动机信"]

    # 软删：列表与详情都不再可见。
    assert client.delete(f"/api/v1/material-templates/{template['id']}", headers=creator_h).status_code == 204
    assert client.get("/api/v1/material-templates", headers=admin_h).json()["items"] == []
    assert client.get(f"/api/v1/material-templates/{template['id']}", headers=admin_h).status_code == 404

    # 学生走所有模板写接口均 403。
    assert create_template(client, student_h).status_code == 403
    assert client.patch(f"/api/v1/material-templates/{template['id']}", headers=student_h,
                        json={"name": "x"}).status_code == 403
    assert client.delete(f"/api/v1/material-templates/{template['id']}",
                         headers=student_h).status_code == 403
    assert client.post(f"/api/v1/material-templates/{template['id']}/apply",
                       headers=student_h, json={"student_ids": [1]}).status_code == 403
    assert client.post("/api/v1/material-templates/extract", headers=student_h,
                       files={"file": ("a.pdf", b"x")}).status_code == 403


def test_manual_create_validation_and_audit(client, db, db_engine):
    employee = make_member(db, role="employee")
    headers = login(client, employee)

    empty = client.post("/api/v1/material-templates", headers=headers, json={
        "name": "空模板", "items": [],
    })
    assert empty.status_code == 400

    blank_item = client.post("/api/v1/material-templates", headers=headers, json={
        "name": "模板", "items": [{"name": "   "}],
    })
    assert blank_item.status_code == 400

    created = create_template(client, headers)
    assert created.status_code == 201

    _, changes = latest_audit(db_engine, "createMaterialTemplate")
    objects = {change["object_type"] for change in changes}
    assert "material_template" in objects and "material_template_item" in objects


def test_template_list_is_company_wide_except_students(client, db):
    manager = make_member(db, role="manager")
    leader = make_member(db, role="team_leader")
    employee = make_member(db, role="employee")
    student = make_member(db, role="student")

    created = create_template(client, login(client, employee)).json()
    for account in (manager, leader):
        response = client.get("/api/v1/material-templates", headers=login(client, account))
        assert response.status_code == 200
        assert created["id"] in [item["id"] for item in response.json()["items"]]
    assert client.get("/api/v1/material-templates", headers=login(client, student)).status_code == 403


def test_template_not_found(client, db):
    employee = make_member(db, role="employee")
    headers = login(client, employee)
    assert client.get("/api/v1/material-templates/99999", headers=headers).status_code == 404
    assert client.patch("/api/v1/material-templates/99999", headers=headers,
                        json={"name": "x"}).status_code == 404
    assert client.delete("/api/v1/material-templates/99999", headers=headers).status_code == 404
