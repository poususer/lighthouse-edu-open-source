from datetime import datetime
from secrets import token_hex

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.factories import make_user

SERVICE_TOKEN = token_hex(24)


def login(client, account) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": account.username, "password": account.password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def agent_headers(account) -> dict:
    return {"X-Service-Token": SERVICE_TOKEN, "X-Acting-User-Id": str(account.id)}


def add_student(db: Session, *, class_teacher_id: int | None = None, school: str = "示例大学"):
    account = make_user(db, role="student")
    db.execute(text("""
        UPDATE student_info
        SET student_no = :student_no, school = :school, class_teacher_id = :teacher
        WHERE user_id = :user_id
    """), {
        "student_no": f"S{account.id:04d}",
        "school": school,
        "teacher": class_teacher_id,
        "user_id": account.id,
    })
    db.commit()
    student_id = db.execute(
        text("SELECT id FROM student_info WHERE user_id = :user_id"), {"user_id": account.id},
    ).scalar_one()
    db.commit()
    return account, student_id


def add_handler(db: Session, *, employee_id: int, student_id: int) -> None:
    now = datetime(2026, 11, 27, 9, 0, 0)
    db.execute(text("""
        INSERT INTO application_progress
            (student_id, target_school, stage, handler_id, create_time, update_time)
        VALUES (:student_id, '示例大学', 'document_prep', :handler_id, :now, :now)
    """), {"student_id": student_id, "handler_id": employee_id, "now": now})
    db.commit()


def create_leave(client, headers: dict, **overrides):
    payload = {
        "leave_type": "sick",
        "start_time": "2026-12-01T09:00:00+08:00",
        "end_time": "2026-12-02T18:00:00+08:00",
        "reason": "发烧，需要休息",
    }
    payload.update(overrides)
    return client.post("/api/v1/leave-requests", json=payload, headers=headers)


def decide(client, headers: dict, request_id: int, *, decision: str = "approved",
           comment: str | None = "同意"):
    payload = {"decision": decision}
    if comment is not None:
        payload["comment"] = comment
    return client.post(
        f"/api/v1/leave-requests/{request_id}/decision", json=payload, headers=headers,
    )


def create_ticket(client, headers: dict, **overrides):
    payload = {
        "ticket_type": "complaint",
        "category": "签证办理",
        "title": "签证材料问题",
        "content": "材料被退回，需要重新提交",
        "detail": "详细说明",
    }
    payload.update(overrides)
    return client.post("/api/v1/feedback-tickets", json=payload, headers=headers)


def create_score(client, headers: dict, student_id: int, **overrides):
    payload = {
        "course_name": "高等数学",
        "score": 88,
        "semester": "2026-2027-1",
        "credit": 3,
    }
    payload.update(overrides)
    return client.post(
        f"/api/v1/students/{student_id}/scores", json=payload, headers=headers,
    )
