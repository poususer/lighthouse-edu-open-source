from sqlalchemy import text

from tests.deadline_template.helpers import (
    add_student,
    apply,
    create_template,
    login,
    make_member,
)


def deadlines(client, headers, student_id):
    response = client.get(
        f"/api/v1/students/{student_id}/deadlines",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_apply_single_generates_relative_dates_and_snapshot(client, db):
    teacher = make_member(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    headers = login(client, teacher)
    template = create_template(client, headers).json()

    response = apply(client, headers, template["id"], [student_id])
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["inserted_total"] == 3 and summary["skipped_total"] == 0
    assert summary["students"] == [{"student_id": student_id, "inserted": 3, "skipped": 0}]

    rows = deadlines(client, headers, student_id)
    assert [row["title"] for row in rows] == ["提交网申", "签证材料", "开学报到"]
    assert rows[0]["deadline"][:10] == "2026-08-02"
    assert rows[1]["deadline"][:10] == "2026-08-25"
    assert rows[2]["deadline"][:10] == "2026-09-01"
    assert rows[0]["deadline"].endswith("23:59:00+08:00")
    assert rows[0]["reminder_days"] == [7, 3, 1]
    assert rows[2]["reminder_enabled"] is False

    source_ids = db.execute(
        text("SELECT DISTINCT template_id FROM academic_deadline WHERE student_id = :student_id"),
        {"student_id": student_id},
    ).scalars().all()
    assert source_ids == [template["id"]]

    repeated = apply(client, headers, template["id"], [student_id])
    assert repeated.status_code == 200
    assert repeated.json()["inserted_total"] == 0
    assert repeated.json()["skipped_total"] == 3

    changed = client.patch(
        f"/api/v1/deadline-templates/{template['id']}",
        headers=headers,
        json={"items": [{"title": "改名后的节点", "deadline_type": "other", "offset_days": 1}]},
    )
    assert changed.status_code == 200
    assert [row["title"] for row in deadlines(client, headers, student_id)] == [
        "提交网申", "签证材料", "开学报到",
    ]


def test_apply_batch_and_permissions(client, db):
    teacher = make_member(db, role="team_leader")
    other_teacher = make_member(db, role="team_leader")
    employee = make_member(db, role="employee")
    admin = make_member(db, role="admin")
    students = [add_student(db, class_teacher_id=teacher.id)[1] for _ in range(3)]
    _, other_student = add_student(db, class_teacher_id=other_teacher.id)

    teacher_h = login(client, teacher)
    template = create_template(client, login(client, admin)).json()

    allowed = apply(client, teacher_h, template["id"], students)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["inserted_total"] == 9
    assert [row["inserted"] for row in allowed.json()["students"]] == [3, 3, 3]

    denied = apply(client, teacher_h, template["id"], [other_student])
    assert denied.status_code == 403
    assert denied.json()["code"] == "FORBIDDEN"

    batch = apply(client, teacher_h, template["id"], [students[0], other_student])
    assert batch.status_code == 200, batch.text
    assert batch.json()["students"][0]["skipped"] == 3
    assert batch.json()["students"][1]["error"] == "无权为该学生套用节点模板"

    employee_denied = apply(client, login(client, employee), template["id"], [students[0]])
    assert employee_denied.status_code == 403

    admin_allowed = apply(client, login(client, admin), template["id"], [other_student], "2027-01-10")
    assert admin_allowed.status_code == 200
    rows = deadlines(client, login(client, admin), other_student)
    assert rows[0]["deadline"][:10] == "2026-12-11"
