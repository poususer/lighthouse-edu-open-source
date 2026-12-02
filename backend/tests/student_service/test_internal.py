from tests.factories import make_user
from tests.student_service.helpers import (
    SERVICE_TOKEN, add_student, agent_headers, create_ticket, login,
)

LEAVE_PAYLOAD = {
    "leave_type": "personal",
    "start_time": "2026-12-05T09:00:00+08:00",
    "end_time": "2026-12-05T18:00:00+08:00",
    "reason": "家中有事",
}


def test_internal_requires_service_token(client, db):
    student, _ = add_student(db)

    response = client.post(
        "/api/v1/internal/ai/leave-requests",
        json=LEAVE_PAYLOAD,
        headers={"X-Acting-User-Id": str(student.id)},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_internal_requires_acting_user(client):
    response = client.get(
        "/api/v1/internal/ai/leave-requests",
        headers={"X-Service-Token": SERVICE_TOKEN},
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_internal_leave_flow_uses_acting_student(client, db):
    student, _ = add_student(db)
    headers = agent_headers(student)

    created = client.post("/api/v1/internal/ai/leave-requests", json=LEAVE_PAYLOAD, headers=headers)
    listed = client.get("/api/v1/internal/ai/leave-requests", headers=headers)

    assert created.status_code == 201
    assert created.json()["status"] == "pending"
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == created.json()["id"]


def test_internal_score_create_and_list(client, db):
    student, student_id = add_student(db)
    admin = make_user(db, role="admin")

    created = client.post(
        f"/api/v1/internal/ai/scores?student_id={student_id}",
        json={"course_name": "线性代数", "score": 92, "semester": "2026-2027-1", "credit": 2},
        headers=agent_headers(admin),
    )
    listed = client.get("/api/v1/internal/ai/scores", headers=agent_headers(student))

    assert created.status_code == 201
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["course_name"] == "线性代数"


def test_internal_staff_score_list_requires_student(client, db):
    admin = make_user(db, role="admin")

    response = client.get("/api/v1/internal/ai/scores", headers=agent_headers(admin))

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"


def test_internal_feedback_update_reuses_rules(client, db):
    teacher = make_user(db, role="team_leader")
    replacement = make_user(db, role="employee")
    student, _ = add_student(db, class_teacher_id=teacher.id)
    ticket_id = create_ticket(client, login(client, student)).json()["id"]

    response = client.patch(
        f"/api/v1/internal/ai/feedback-tickets/{ticket_id}",
        json={"assignee_id": replacement.id},
        headers=agent_headers(teacher),
    )

    assert response.status_code == 200
    assert response.json()["assignee_id"] == replacement.id


def test_manager_cannot_read_or_resolve_other_department(client, db):
    from sqlalchemy import text
    teacher = make_user(db, role='team_leader')
    manager = make_user(db, role='manager')
    db.execute(text('UPDATE sys_user SET department=:dept WHERE id=:id'),
               {'dept': '另一部门', 'id': teacher.id})
    db.commit()
    student, student_id = add_student(db, class_teacher_id=teacher.id)
    ticket = create_ticket(client, login(client, student)).json()['id']
    internal = agent_headers(manager)
    assert client.get('/api/v1/internal/ai/scores', params={'student_id': student_id},
                      headers=internal).status_code == 403
    assert client.get('/api/v1/internal/ai/feedback-tickets', headers=internal).json()['total'] == 0
    assert client.post(f'/api/v1/feedback-tickets/{ticket}/resolve', headers=login(client, manager),
                       json={'solution': '处理'}).status_code == 403
