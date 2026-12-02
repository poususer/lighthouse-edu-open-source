from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.factories import make_user


def login(client, account) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": account.username, "password": account.password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_member(db: Session, *, role: str, department: str = "教务"):
    account = make_user(db, role=role)
    if department != "教务":
        db.execute(
            text("UPDATE sys_user SET department = :department WHERE id = :id"),
            {"department": department, "id": account.id},
        )
        db.commit()
    return account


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
    return account, student_id


def add_handler(db: Session, *, employee_id: int, student_id: int) -> None:
    now = datetime(2026, 12, 1, 9, 0, 0)
    db.execute(text("""
        INSERT INTO application_progress
            (student_id, target_school, stage, handler_id, create_time, update_time)
        VALUES (:student_id, '示例大学', 'document_prep', :handler_id, :now, :now)
    """), {"student_id": student_id, "handler_id": employee_id, "now": now})
    db.commit()


def create_material(client, headers: dict, student_id: int, **overrides):
    payload = {"name": "护照扫描件", "description": "首页与签证页", "required": True}
    payload.update(overrides)
    return client.post(f"/api/v1/students/{student_id}/materials", json=payload, headers=headers)


def upload(client, headers: dict, material_id: int, *, name: str = "passport.pdf",
           data: bytes = b"passport-content"):
    return client.post(
        f"/api/v1/materials/{material_id}/upload",
        files={"file": (name, data)}, headers=headers,
    )
