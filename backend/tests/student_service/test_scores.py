from tests.factories import make_user
from tests.student_service.helpers import add_handler, add_student, create_score, login

SCORES = "/api/v1/scores"


def test_student_sees_only_own_scores(client, db):
    admin = make_user(db, role="admin")
    first, first_id = add_student(db)
    second, second_id = add_student(db)
    assert create_score(client, login(client, admin), first_id, course_name="数学").status_code == 201
    assert create_score(client, login(client, admin), second_id, course_name="物理").status_code == 201
    headers = login(client, first)

    own = client.get("/api/v1/students/me/scores", headers=headers)

    assert own.status_code == 200
    assert own.json()["total"] == 1
    assert own.json()["items"][0]["student_id"] == first_id

    forbidden = client.get(f"/api/v1/students/{second_id}/scores", headers=headers)
    assert forbidden.status_code == 403


def test_team_leader_sees_class_scores_only(client, db):
    leader = make_user(db, role="team_leader")
    other_leader = make_user(db, role="team_leader")
    admin = make_user(db, role="admin")
    mine, mine_id = add_student(db, class_teacher_id=leader.id)
    theirs, theirs_id = add_student(db, class_teacher_id=other_leader.id)
    create_score(client, login(client, admin), mine_id)
    create_score(client, login(client, admin), theirs_id)
    headers = login(client, leader)

    assert client.get(f"/api/v1/students/{mine_id}/scores", headers=headers).status_code == 200
    assert client.get(f"/api/v1/students/{theirs_id}/scores", headers=headers).status_code == 403


def test_employee_sees_handled_student_scores_only(client, db):
    employee = make_user(db, role="employee")
    admin = make_user(db, role="admin")
    mine, mine_id = add_student(db)
    theirs, theirs_id = add_student(db)
    add_handler(db, employee_id=employee.id, student_id=mine_id)
    create_score(client, login(client, admin), mine_id)
    create_score(client, login(client, admin), theirs_id)
    headers = login(client, employee)

    assert client.get(f"/api/v1/students/{mine_id}/scores", headers=headers).status_code == 200
    assert client.get(f"/api/v1/students/{theirs_id}/scores", headers=headers).status_code == 403


def test_employee_class_teacher_sees_class_scores(client, db):
    teacher = make_user(db, role="employee")
    admin = make_user(db, role="admin")
    mine, mine_id = add_student(db, class_teacher_id=teacher.id)
    theirs, theirs_id = add_student(db)
    create_score(client, login(client, admin), mine_id)
    create_score(client, login(client, admin), theirs_id)
    headers = login(client, teacher)

    response = client.get(f"/api/v1/students/{mine_id}/scores", headers=headers)
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert client.get(f"/api/v1/students/{theirs_id}/scores", headers=headers).status_code == 403


def test_manager_sees_only_department_scores(client, db):
    manager = make_user(db, role="manager")
    admin = make_user(db, role="admin")
    teacher = make_user(db, role="team_leader")
    first, first_id = add_student(db, class_teacher_id=teacher.id)
    second, second_id = add_student(db)
    create_score(client, login(client, admin), first_id)
    create_score(client, login(client, admin), second_id)
    headers = login(client, manager)

    assert client.get(f"/api/v1/students/{first_id}/scores", headers=headers).status_code == 200
    assert client.get(f"/api/v1/students/{second_id}/scores", headers=headers).status_code == 403


def test_duplicate_score_is_conflict(client, db):
    admin = make_user(db, role="admin")
    _, student_id = add_student(db)
    headers = login(client, admin)
    assert create_score(client, headers, student_id).status_code == 201

    response = create_score(client, headers, student_id)

    assert response.status_code == 409
    assert response.json()["code"] == "DUPLICATE_SCORE"


def test_update_score_only_changes_score_and_credit(client, db):
    admin = make_user(db, role="admin")
    _, student_id = add_student(db)
    headers = login(client, admin)
    score = create_score(client, headers, student_id, score=80, credit=3).json()

    response = client.patch(
        f"{SCORES}/{score['id']}",
        json={"score": 91, "credit": 4, "course_name": "改名", "semester": "2099-1"},
        headers=headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["score"] == 91
    assert body["credit"] == 4
    assert body["course_name"] == "高等数学"
    assert body["semester"] == "2026-2027-1"


def test_create_score_records_current_staff(client, db):
    employee = make_user(db, role="employee")
    _, student_id = add_student(db)
    add_handler(db, employee_id=employee.id, student_id=student_id)

    response = create_score(client, login(client, employee), student_id)

    assert response.status_code == 201
    assert response.json()["recorded_by"] == employee.id


def test_student_cannot_create_or_update_scores(client, db):
    student, student_id = add_student(db)
    headers = login(client, student)

    create = create_score(client, headers, student_id)
    update = client.patch(f"{SCORES}/1", json={"score": 90}, headers=headers)

    assert create.status_code == 403
    assert update.status_code == 403
