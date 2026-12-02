from sqlalchemy import text

from tests.factories import make_user
from tests.student_service.helpers import add_handler, add_student, login


def test_roster_scope_follows_role(client, db):
    admin = make_user(db, role="admin")
    teacher = make_user(db, role="team_leader")
    _, mine = add_student(db, class_teacher_id=teacher.id)
    _, other = add_student(db)

    admin_headers = login(client, admin)
    body = client.get("/api/v1/students", headers=admin_headers, params={"page_size": 200}).json()
    ids = {row["id"] for row in body["items"]}
    assert {mine, other} <= ids

    teacher_headers = login(client, teacher)
    body = client.get("/api/v1/students", headers=teacher_headers).json()
    assert [row["id"] for row in body["items"]] == [mine]
    assert body["items"][0]["class_teacher_name"] == teacher.username

    manager = make_user(db, role="manager")
    manager_headers = login(client, manager)
    body = client.get("/api/v1/students", headers=manager_headers).json()
    assert [row["id"] for row in body["items"]] == [mine]

    handler = make_user(db, role="employee")
    add_handler(db, employee_id=handler.id, student_id=other)
    handler_headers = login(client, handler)
    body = client.get("/api/v1/students", headers=handler_headers).json()
    assert [row["id"] for row in body["items"]] == [other]

    _, student_id = add_student(db)
    student = make_user(db, role="student")
    response = client.get("/api/v1/students", headers=login(client, student))
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_admin_creates_student_account_with_profile(client, db):
    admin = make_user(db, role="admin")
    teacher = make_user(db, role="team_leader")
    headers = login(client, admin)

    response = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "stu-new-01",
        "password": "initial-pass-123",
        "real_name": "新同学",
        "user_type": "student",
        "role_code": "student",
        "department": "国际学院",
        "student": {
            "student_no": "S2026001",
            "school": "慕尼黑工业大学",
            "major": "机械工程",
            "grade": "大一",
            "abroad_country": "德国",
            "class_teacher_id": teacher.id,
            "enroll_date": "2026-09-01",
        },
    })
    assert response.status_code == 201, response.text
    user_id = response.json()["id"]

    student_id = db.execute(
        text("SELECT id FROM student_info WHERE user_id = :uid"), {"uid": user_id}
    ).scalar_one()
    profile = client.get(f"/api/v1/students/{student_id}", headers=headers).json()
    assert profile["real_name"] == "新同学"
    assert profile["student_no"] == "S2026001"
    assert profile["school"] == "慕尼黑工业大学"
    assert profile["class_teacher_id"] == teacher.id

    body = client.get("/api/v1/students", headers=headers).json()
    assert any(row["id"] == student_id for row in body["items"])


def test_first_login_must_change_password(client, db):
    admin = make_user(db, role="admin")
    headers = login(client, admin)
    response = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "stu-change-01",
        "password": "initial-pass-123",
        "real_name": "改密同学",
        "user_type": "student",
        "role_code": "student",
        "student": {"school": "示例大学"},
    })
    assert response.status_code == 201, response.text

    login_response = client.post("/api/v1/auth/login", json={
        "username": "stu-change-01", "password": "initial-pass-123",
    })
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]
    assert login_response.json()["user"]["must_change_password"] is True
    student_headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/v1/auth/me", headers=student_headers).status_code == 200
    blocked = client.get("/api/v1/students/me", headers=student_headers)
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "PASSWORD_CHANGE_REQUIRED"
    event = client.post("/api/v1/events/1/registrations", headers=student_headers, json={})
    assert event.status_code == 403 and event.json()["code"] == "PASSWORD_CHANGE_REQUIRED"

    changed = client.post("/api/v1/auth/change-password", headers=student_headers, json={
        "old_password": "initial-pass-123", "new_password": "new-pass-456",
    })
    assert changed.status_code == 204, changed.text
    me = client.get("/api/v1/auth/me", headers=student_headers).json()
    assert me["must_change_password"] is False
    assert client.get("/api/v1/students/me", headers=student_headers).status_code == 200


def test_student_fields_rejected_for_non_student(client, db):
    admin = make_user(db, role="admin")
    headers = login(client, admin)

    response = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "emp-with-profile",
        "password": "initial-pass-123",
        "real_name": "错填员工",
        "user_type": "employee",
        "role_code": "employee",
        "student": {"school": "示例大学"},
    })
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_team_leader_sees_student_tickets(client, db):
    teacher = make_user(db, role="team_leader")
    mine_account, student_id = add_student(db, class_teacher_id=teacher.id)
    other_account, other_student = add_student(db)
    for account, student in ((mine_account, student_id), (other_account, other_student)):
        response = client.post("/api/v1/feedback-tickets", headers=login(client, account),
                               json={"ticket_type": "consult", "title": "咨询", "content": f"学生 {student} 的反馈"})
        assert response.status_code in (200, 201), response.text

    body = client.get("/api/v1/feedback-tickets", headers=login(client, teacher),
                      params={"student_id": student_id}).json()
    assert body["total"] == 1
    assert body["items"][0]["student_id"] == student_id


def test_profile_write_only_admin_or_class_teacher(client, db):
    admin = make_user(db, role="admin")
    teacher = make_user(db, role="team_leader")
    other_teacher = make_user(db, role="team_leader")
    manager = make_user(db, role="manager")
    handler = make_user(db, role="employee")

    student_account, student_id = add_student(db, class_teacher_id=teacher.id)
    other_account, other_student = add_student(db)
    add_handler(db, employee_id=handler.id, student_id=student_id)

    # 主管、普通员工（即使已是负责顾问）、其他班主任都只能看不能改。
    for account in (manager, handler):
        headers = login(client, account)
        assert client.get(f"/api/v1/students/{student_id}", headers=headers).status_code == 200
        blocked = client.patch(f"/api/v1/students/{student_id}", headers=headers,
                               json={"school": "越权大学"})
        assert blocked.status_code == 403, blocked.text

    teacher_headers = login(client, teacher)
    ok = client.patch(f"/api/v1/students/{student_id}", headers=teacher_headers,
                      json={"school": "本班大学"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["school"] == "本班大学"
    assert client.patch(f"/api/v1/students/{other_student}", headers=teacher_headers,
                        json={"school": "越权大学"}).status_code == 403
    # 归属变更只走专用转交接口，编辑学籍时拒绝此字段。
    for account in (admin, teacher):
        assert client.patch(f"/api/v1/students/{student_id}", headers=login(client, account),
                            json={"class_teacher_id": other_teacher.id}).status_code == 400

    # 班主任也可能是普通员工角色；只要 class_teacher_id 指向本人即可改。
    employee_teacher = make_user(db, role="employee")
    _, employee_student = add_student(db, class_teacher_id=employee_teacher.id)
    employee_headers = login(client, employee_teacher)
    roster = client.get("/api/v1/students", headers=employee_headers).json()
    assert [row["id"] for row in roster["items"]] == [employee_student]
    employee_ok = client.patch(f"/api/v1/students/{employee_student}", headers=employee_headers,
                               json={"grade": "大二"})
    assert employee_ok.status_code == 200, employee_ok.text

    # 学生只能看自己的学籍。
    student_headers = login(client, student_account)
    own = client.get(f"/api/v1/students/{student_id}", headers=student_headers)
    assert own.status_code == 200, own.text
    assert client.get(f"/api/v1/students/{other_student}", headers=student_headers).status_code == 403
