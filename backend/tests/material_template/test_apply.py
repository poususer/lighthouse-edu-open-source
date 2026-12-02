from sqlalchemy import text

from tests.material_template.helpers import (
    add_handler,
    add_student,
    create_material,
    create_template,
    login,
    make_member,
    upload,
)


def material_rows(client, headers, student_id):
    response = client.get(f"/api/v1/students/{student_id}/materials", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def apply(client, headers, template_id, student_ids):
    return client.post(f"/api/v1/material-templates/{template_id}/apply",
                       headers=headers, json={"student_ids": student_ids})


def test_apply_single_copies_entries_and_snapshot(client, db):
    teacher = make_member(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    headers = login(client, teacher)
    template = create_template(client, headers).json()

    response = apply(client, headers, template["id"], [student_id])
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["inserted_total"] == 3 and summary["skipped_total"] == 0
    assert summary["students"] == [{"student_id": student_id, "inserted": 3, "skipped": 0}]

    items = material_rows(client, headers, student_id)
    assert [item["name"] for item in items] == ["护照首页", "成绩单", "语言证书"]
    assert all(item["status"] == "pending" for item in items)
    assert items[0]["required"] is True and items[2]["required"] is False
    # 格式要求合并进说明，避免 15C 表结构新增字段。
    assert "格式要求：PDF，彩色扫描" in items[0]["description"]

    source_ids = db.execute(text("SELECT DISTINCT template_id FROM student_material")).scalars().all()
    assert source_ids == [template["id"]]

    # 快照语义：改模板不影响已套用的学生材料。
    changed = client.patch(f"/api/v1/material-templates/{template['id']}", headers=headers, json={
        "items": [{"name": "改名后的护照", "required": True}],
    })
    assert changed.status_code == 200
    names = [item["name"] for item in material_rows(client, headers, student_id)]
    assert names == ["护照首页", "成绩单", "语言证书"]


def test_apply_batch_five_students(client, db):
    teacher = make_member(db, role="team_leader")
    students = [add_student(db, class_teacher_id=teacher.id)[1] for _ in range(5)]
    headers = login(client, teacher)
    template = create_template(client, headers).json()

    response = apply(client, headers, template["id"], students)
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["inserted_total"] == 15
    assert summary["skipped_total"] == 0
    assert [row["inserted"] for row in summary["students"]] == [3, 3, 3, 3, 3]
    for student_id in students:
        assert len(material_rows(client, headers, student_id)) == 3


def test_apply_skips_same_name_entries(client, db):
    teacher = make_member(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    headers = login(client, teacher)
    template = create_template(client, headers).json()
    existing = create_material(client, headers, student_id, name="  护照首页  ")
    assert existing.status_code == 201

    response = apply(client, headers, template["id"], [student_id])
    assert response.status_code == 200
    summary = response.json()
    assert summary["students"][0]["inserted"] == 2
    assert summary["students"][0]["skipped"] == 1
    names = [item["name"] for item in material_rows(client, headers, student_id)]
    assert names.count("护照首页") == 1
    assert sorted(names) == sorted(["护照首页", "成绩单", "语言证书"])


def test_apply_permission_follows_material_rules(client, db):
    handler = make_member(db, role="employee")
    other = make_member(db, role="employee")
    admin = make_member(db, role="admin")
    student_account, student_id = add_student(db)
    other_student, other_student_id = add_student(db)
    add_handler(db, employee_id=handler.id, student_id=student_id)

    handler_h = login(client, handler)
    template = create_template(client, login(client, admin)).json()

    # 单个学生无权 -> 直接 403。
    denied = apply(client, handler_h, template["id"], [other_student_id])
    assert denied.status_code == 403 and denied.json()["code"] == "FORBIDDEN"
    assert apply(client, handler_h, template["id"], [99999]).status_code == 404

    # 自己负责的学生可以套用。
    allowed = apply(client, handler_h, template["id"], [student_id])
    assert allowed.status_code == 200 and allowed.json()["inserted_total"] == 3

    # 批量时逐学生返回失败，不影响有权限的学生。
    batch = apply(client, handler_h, template["id"], [student_id, other_student_id])
    assert batch.status_code == 200, batch.text
    summary = batch.json()
    assert summary["students"][0]["student_id"] == student_id
    assert summary["students"][0]["skipped"] == 3
    assert summary["students"][1] == {
        "student_id": other_student_id,
        "inserted": 0,
        "skipped": 0,
        "error": "无权为该学生套用模板",
    }

    # 管理员可以套给任何学生。
    assert apply(client, login(client, admin), template["id"], [other_student_id]).status_code == 200

    # 其他员工（既非班主任也非顾问）403。
    assert apply(client, login(client, other), template["id"], [student_id]).status_code == 403


def test_material_chain_still_works_after_apply(client, db):
    teacher = make_member(db, role="team_leader")
    student_account, student_id = add_student(db, class_teacher_id=teacher.id)
    teacher_h = login(client, teacher)
    student_h = login(client, student_account)
    template = create_template(client, teacher_h).json()
    assert apply(client, teacher_h, template["id"], [student_id]).status_code == 200

    target = next(item for item in material_rows(client, teacher_h, student_id)
                  if item["name"] == "护照首页")
    uploaded = upload(client, student_h, target["id"], name="passport.pdf", data=b"passport")
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["status"] == "uploaded"

    reviewed = client.post(f"/api/v1/materials/{target['id']}/review", headers=teacher_h,
                           json={"decision": "received"})
    assert reviewed.status_code == 200 and reviewed.json()["status"] == "received"

    # 学生仍能看到套用进来的其他待办。
    mine = client.get("/api/v1/students/me/materials", headers=student_h).json()["items"]
    assert {item["name"] for item in mine} == {"护照首页", "成绩单", "语言证书"}
