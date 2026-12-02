import json
from datetime import datetime
from secrets import token_hex

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.academic import repository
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


def add_student(db: Session, *, class_teacher_id: int | None = None):
    account = make_user(db, role="student")
    db.execute(text("""
        UPDATE student_info
        SET student_no = :student_no, school = '示例大学', class_teacher_id = :teacher
        WHERE user_id = :user_id
    """), {
        "student_no": f"S{account.id:04d}",
        "teacher": class_teacher_id,
        "user_id": account.id,
    })
    db.commit()
    student_id = db.execute(
        text("SELECT id FROM student_info WHERE user_id = :user_id"), {"user_id": account.id},
    ).scalar_one()
    db.commit()
    return account, student_id


def add_deadline(
    db: Session,
    *,
    student_id: int | None,
    title: str = "学业节点",
    deadline_type: str = "paper",
    when: datetime = datetime(2026, 12, 1, 9, 0, 0),
    status: str = "pending",
    description: str | None = None,
    reminder_enabled: int | None = None,
    reminder_days: list[int] | None = None,
) -> int:
    values = dict(
        student_id=student_id,
        deadline_type=deadline_type,
        title=title,
        description=description,
        deadline=when,
        status=status,
    )
    if reminder_enabled is not None:
        values["reminder_enabled"] = reminder_enabled
    if reminder_days is not None:
        values["reminder_days"] = json.dumps(reminder_days)
    result = db.execute(repository.academic_deadline.insert().values(**values))
    db.commit()
    return int(result.inserted_primary_key[0])


def add_progress(
    db: Session,
    *,
    student_id: int,
    target_school: str = "示例大学",
    target_major: str | None = None,
    stage: str = "document_prep",
    handler_id: int | None = None,
    deadline=None,
    next_action: str | None = None,
    progress_detail: str | None = None,
) -> int:
    result = db.execute(repository.application_progress.insert().values(
        student_id=student_id,
        target_school=target_school,
        target_major=target_major,
        stage=stage,
        progress_detail=progress_detail,
        deadline=deadline,
        next_action=next_action,
        handler_id=handler_id,
    ))
    db.commit()
    return int(result.inserted_primary_key[0])
