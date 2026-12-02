from datetime import datetime

from sqlalchemy import text

from tests.academic.helpers import (
    add_deadline, add_progress, add_student, agent_headers, login,
)
from tests.factories import make_user

DEADLINES = "/api/v1/students/me/deadlines"
PROGRESS = "/api/v1/students/me/progress"


def test_student_sees_own_and_general_deadlines_sorted(client, db):
    student, student_id = add_student(db)
    other, other_id = add_student(db)
    own = add_deadline(db, student_id=student_id, title="论文开题",
                       when=datetime(2026, 12, 1, 9, 0, 0))
    general = add_deadline(db, student_id=None, title="签证材料",
                           when=datetime(2026, 12, 5, 9, 0, 0))
    add_deadline(db, student_id=other_id, title="别人的节点",
                 when=datetime(2026, 11, 30, 9, 0, 0))

    response = client.get(DEADLINES, headers=login(client, student))

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body] == [own, general]
    assert body[0]["deadline"].endswith("+08:00")


def test_deadline_status_filter(client, db):
    student, student_id = add_student(db)
    done = add_deadline(db, student_id=student_id, status="done")
    add_deadline(db, student_id=student_id, status="pending")

    response = client.get(
        DEADLINES, params={"status": "done"}, headers=login(client, student),
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [done]


def test_progress_ordered_by_stage_with_handler_name(client, db):
    student, student_id = add_student(db)
    handler = make_user(db, role="employee")
    add_progress(db, student_id=student_id, stage="enrolled", target_school="B 大学")
    add_progress(db, student_id=student_id, stage="document_prep", target_school="A 大学",
                 handler_id=handler.id, next_action="准备成绩单")

    response = client.get(PROGRESS, headers=login(client, student))

    assert response.status_code == 200
    body = response.json()
    assert [item["stage"] for item in body] == ["document_prep", "enrolled"]
    assert body[0]["target_school"] == "A 大学"
    assert body[0]["handler_name"] == handler.username
    assert body[0]["next_action"] == "准备成绩单"


def test_user_without_student_profile_gets_403(client, db):
    account = make_user(db, role="student")
    db.execute(text("DELETE FROM student_info WHERE user_id = :user_id"),
               {"user_id": account.id})
    db.commit()

    response = client.get(DEADLINES, headers=login(client, account))

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_A_STUDENT"


def test_internal_deadlines_and_progress_reuse_service(client, db):
    student, student_id = add_student(db)
    deadline = add_deadline(db, student_id=student_id)
    progress = add_progress(db, student_id=student_id, target_school="示例大学")
    headers = agent_headers(student)

    deadlines = client.get("/api/v1/internal/ai/deadlines", headers=headers)
    progresses = client.get("/api/v1/internal/ai/progress", headers=headers)

    assert deadlines.status_code == 200
    assert [item["id"] for item in deadlines.json()] == [deadline]
    assert progresses.status_code == 200
    assert [item["id"] for item in progresses.json()] == [progress]


def test_internal_deadlines_require_service_token(client, db):
    student, _ = add_student(db)

    response = client.get(
        "/api/v1/internal/ai/deadlines",
        headers={"X-Acting-User-Id": str(student.id)},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_internal_academic_endpoints_are_student_only(client, db):
    employee = make_user(db, role="employee")

    response = client.get("/api/v1/internal/ai/deadlines", headers=agent_headers(employee))

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_A_STUDENT"
