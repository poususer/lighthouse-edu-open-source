from tests.factories import make_user
from tests.student_service.helpers import add_handler, add_student, login


def test_admin_reads_student_profile(client, db):
    admin = make_user(db, role="admin")
    student, student_id = add_student(db, school="北京大学")
    headers = login(client, admin)

    response = client.get(f"/api/v1/students/{student_id}", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["username"] == student.username
    assert body["school"] == "北京大学"
    assert body["status"] == "active"


def test_missing_student_is_404(client, db):
    admin = make_user(db, role="admin")
    headers = login(client, admin)

    assert client.get("/api/v1/students/9999", headers=headers).status_code == 404
    response = client.patch("/api/v1/students/9999", json={"school": "X"}, headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == "STUDENT_NOT_FOUND"


def test_class_teacher_updates_own_student_only(client, db):
    teacher = make_user(db, role="team_leader")
    other_teacher = make_user(db, role="team_leader")
    _, mine = add_student(db, class_teacher_id=teacher.id)
    _, theirs = add_student(db, class_teacher_id=other_teacher.id)
    headers = login(client, teacher)

    response = client.patch(f"/api/v1/students/{mine}", json={
        "school": "多伦多大学", "major": "计算机", "grade": "研一",
        "abroad_country": "加拿大", "enroll_date": "2026-09-01", "status": "suspended",
    }, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["school"], body["major"], body["grade"]) == ("多伦多大学", "计算机", "研一")
    assert body["abroad_country"] == "加拿大"
    assert body["enroll_date"] == "2026-09-01"
    assert body["status"] == "suspended"

    assert client.get(f"/api/v1/students/{theirs}", headers=headers).status_code == 403
    assert client.patch(f"/api/v1/students/{theirs}", json={"school": "X"},
                        headers=headers).status_code == 403


def test_team_leader_class_teacher_can_manage(client, db):
    teacher = make_user(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)
    headers = login(client, teacher)

    assert client.get(f"/api/v1/students/{student_id}", headers=headers).status_code == 200
    response = client.patch(f"/api/v1/students/{student_id}",
                            json={"school": "早稻田大学"}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["school"] == "早稻田大学"


def test_manager_sees_department_and_handler_sees_handled(client, db):
    manager = make_user(db, role="manager")
    teacher = make_user(db, role="team_leader")
    _, student_id = add_student(db, class_teacher_id=teacher.id)

    manager_headers = login(client, manager)
    assert client.get(f"/api/v1/students/{student_id}", headers=manager_headers).status_code == 200

    handler = make_user(db, role="employee")
    add_handler(db, employee_id=handler.id, student_id=student_id)
    handler_headers = login(client, handler)
    assert client.get(f"/api/v1/students/{student_id}", headers=handler_headers).status_code == 200

    outsider = make_user(db, role="employee")
    outsider_headers = login(client, outsider)
    assert client.get(f"/api/v1/students/{student_id}", headers=outsider_headers).status_code == 403


def test_update_profile_rejects_class_teacher_field(client, db):
    admin = make_user(db, role="admin")
    new_teacher = make_user(db, role="team_leader")
    _, student_id = add_student(db)
    headers = login(client, admin)

    response = client.patch(f"/api/v1/students/{student_id}",
                            json={"class_teacher_id": new_teacher.id}, headers=headers)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    assert client.get(f"/api/v1/students/{student_id}", headers=headers).json()[
        "class_teacher_id"] is None


def test_null_field_is_rejected(client, db):
    admin = make_user(db, role="admin")
    _, student_id = add_student(db)
    headers = login(client, admin)

    response = client.patch(f"/api/v1/students/{student_id}", json={"school": None}, headers=headers)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
