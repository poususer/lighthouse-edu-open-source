from sqlalchemy import text

from tests.lead.conftest import login, make_lead, make_staff

PREFIX = "/api/v1/leads"


def convert(client, headers, lead_id, **fields):
    payload = {"username": f"stu{lead_id}", "school": "示例大学", "major": "计算机",
               "grade": "2026 级", "abroad_country": "加拿大"}
    payload.update(fields)
    return client.post(f"{PREFIX}/{lead_id}/convert-to-student", headers=headers, json=payload)


def test_convert_creates_account_and_student_profile(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="signed", contact_info="13800000001")

    response = convert(client, headers, lead_id, password="Student#2026", enroll_date="2026-09-01")

    assert response.status_code == 201
    body = response.json()
    assert body["user_id"] and body["student_id"]
    assert body["username"] == f"stu{lead_id}"
    assert body["student_no"].startswith("S2026")
    assert body["temporary_password"] == "Student#2026"

    user = db.execute(text("""
        SELECT user_type, real_name, contact_info,
               (SELECT role_code FROM sys_role WHERE id = role_id) AS role_code
        FROM sys_user WHERE id = :id
    """), {"id": body["user_id"]}).mappings().one()
    assert dict(user) == {"user_type": "student", "real_name": "测试客户",
                          "contact_info": "13800000001", "role_code": "student"}
    student = db.execute(text("""
        SELECT student_no, school, major, grade, abroad_country, class_teacher_id, status
        FROM student_info WHERE id = :id
    """), {"id": body["student_id"]}).mappings().one()
    assert dict(student) == {"student_no": body["student_no"], "school": "示例大学",
                             "major": "计算机", "grade": "2026 级",
                             "abroad_country": "加拿大", "class_teacher_id": employee.id,
                             "status": "active"}
    linked = db.execute(text("SELECT student_id FROM crm_lead WHERE id = :id"),
                        {"id": lead_id}).scalar_one()
    assert linked == body["student_id"]

    token = client.post("/api/v1/auth/login", json={
        "username": body["username"], "password": "Student#2026",
    }).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/students/me", headers=headers).status_code == 403
    assert client.post("/api/v1/auth/change-password", headers=headers, json={
        "old_password": "Student#2026", "new_password": "Revised#2026",
    }).status_code == 204
    me = client.get("/api/v1/students/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["student_no"] == body["student_no"]


def test_only_signed_lead_can_convert(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="qualified", contact_info="13800000002")

    response = convert(client, headers, lead_id)

    assert response.status_code == 409
    assert response.json()["code"] == "LEAD_NOT_SIGNED"
    assert db.execute(text("SELECT student_id FROM crm_lead WHERE id = :id"),
                      {"id": lead_id}).scalar_one() is None


def test_convert_twice_conflicts(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="signed", contact_info="13800000003")

    assert convert(client, headers, lead_id).status_code == 201
    duplicate = convert(client, headers, lead_id, username=f"stu{lead_id}b")

    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "STUDENT_ALREADY_CREATED"


def test_contact_already_has_student_account(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    existing = make_staff(db, role="student")
    db.execute(text("UPDATE sys_user SET contact_info = :contact WHERE id = :id"),
               {"contact": "138-0000-0004", "id": existing.id})
    db.commit()
    lead_id = make_lead(db, employee.id, status="signed", contact_info="13800000004")

    response = convert(client, headers, lead_id)

    assert response.status_code == 409
    assert response.json()["code"] == "STUDENT_ACCOUNT_EXISTS"


def test_username_taken(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    other = make_staff(db)
    lead_id = make_lead(db, employee.id, status="signed", contact_info="13800000005")

    response = convert(client, headers, lead_id, username=other.username)

    assert response.status_code == 409
    assert response.json()["code"] == "USERNAME_TAKEN"


def test_class_teacher_must_be_active_employee(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    student = make_staff(db, role="student")
    lead_id = make_lead(db, employee.id, status="signed", contact_info="13800000006")

    response = convert(client, headers, lead_id, class_teacher_id=student.id)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_other_employee_cannot_convert(client, db):
    owner = make_staff(db)
    other = make_staff(db)
    lead_id = make_lead(db, owner.id, status="signed", contact_info="13800000007")

    response = convert(client, login(client, other), lead_id)

    assert response.status_code == 404
    assert response.json()["code"] == "LEAD_NOT_FOUND"


def test_password_generated_when_omitted(client, db):
    employee = make_staff(db)
    headers = login(client, employee)
    lead_id = make_lead(db, employee.id, status="signed", contact_info="13800000008")

    body = convert(client, headers, lead_id).json()

    assert len(body["temporary_password"]) == 12
    assert client.post("/api/v1/auth/login", json={
        "username": body["username"], "password": body["temporary_password"],
    }).status_code == 200
