from tests.material.helpers import (
    add_handler,
    add_student,
    create_material,
    login,
    make_member,
    upload,
)


def _overview(client, account, **params):
    response = client.get(
        "/api/v1/materials/overview", params=params, headers=login(client, account),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_overview_scope_filters_and_summary(client, db):
    teacher = make_member(db, role="team_leader")
    other_teacher = make_member(db, role="team_leader", department="市场")
    manager = make_member(db, role="manager")
    other_manager = make_member(db, role="manager", department="市场")
    handler = make_member(db, role="employee")
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    other_student, other_student_id = add_student(db, class_teacher_id=other_teacher.id)
    add_handler(db, employee_id=handler.id, student_id=student_id)

    teacher_h = login(client, teacher)
    student_h = login(client, student)
    other_teacher_h = login(client, other_teacher)

    pending = create_material(client, teacher_h, student_id, name="待上传").json()
    uploaded = create_material(client, teacher_h, student_id, name="待审核").json()
    returned = create_material(client, teacher_h, student_id, name="需补交").json()
    received = create_material(client, teacher_h, student_id, name="已收").json()
    voided = create_material(client, teacher_h, student_id, name="已作废").json()

    upload(client, student_h, uploaded["id"])
    upload(client, student_h, returned["id"])
    returned_response = client.post(
        f"/api/v1/materials/{returned['id']}/review",
        headers=teacher_h,
        json={"decision": "returned", "comment": "缺少签证页"},
    )
    assert returned_response.status_code == 200
    upload(client, student_h, received["id"])
    received_response = client.post(
        f"/api/v1/materials/{received['id']}/review",
        headers=teacher_h,
        json={"decision": "received"},
    )
    assert received_response.status_code == 200
    assert client.post(
        f"/api/v1/materials/{voided['id']}/void", headers=teacher_h,
    ).status_code == 200

    other_pending = create_material(
        client, other_teacher_h, other_student_id, name="其他部门待上传",
    ).json()

    own = _overview(client, teacher)
    assert own["summary"] == {"pending": 1, "uploaded": 1, "received": 1, "returned": 1}
    assert own["total"] == 3
    assert [item["status"] for item in own["items"]] == ["uploaded", "returned", "pending"]
    assert {item["material_id"] for item in own["items"]} == {
        pending["id"], uploaded["id"], returned["id"],
    }

    assert {item["material_id"] for item in _overview(
        client, teacher, status="uploaded",
    )["items"]} == {uploaded["id"]}
    assert {item["material_id"] for item in _overview(
        client, teacher, status="received",
    )["items"]} == {received["id"]}
    all_items = _overview(client, teacher, status="all")
    assert all_items["total"] == 4
    assert voided["id"] not in {item["material_id"] for item in all_items["items"]}

    assert _overview(client, manager)["total"] == 3
    assert {item["material_id"] for item in _overview(
        client, other_manager,
    )["items"]} == {other_pending["id"]}

    assert client.get(
        "/api/v1/materials/overview", headers=student_h,
    ).status_code == 403


def test_overview_paginates(client, db):
    teacher = make_member(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    headers = login(client, teacher)
    created = [
        create_material(client, headers, student_id, name=f"材料 {i}").json()
        for i in range(55)
    ]

    first = _overview(client, teacher)
    assert first["page"] == 1
    assert first["page_size"] == 50
    assert first["total"] == 55
    assert len(first["items"]) == 50
    assert first["summary"]["pending"] == 55

    second = _overview(client, teacher, page=2)
    assert second["page"] == 2
    assert second["total"] == 55
    assert len(second["items"]) == 5
    assert {item["material_id"] for item in first["items"] + second["items"]} == {
        item["id"] for item in created
    }
