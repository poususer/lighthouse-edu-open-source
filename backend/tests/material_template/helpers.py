from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.factories import make_user

ITEMS = [
    {"name": "护照首页", "description": "有效期覆盖整个项目", "required": True,
     "format_hint": "PDF，彩色扫描"},
    {"name": "成绩单", "description": "中英文对照", "required": True},
    {"name": "语言证书", "required": False, "format_hint": "PDF"},
]


def login(client, account) -> dict:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": account.username, "password": account.password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_member(db: Session, *, role: str):
    return make_user(db, role=role)


def add_student(db: Session, *, class_teacher_id: int | None = None):
    account = make_user(db, role="student")
    db.execute(text("""
        UPDATE student_info
        SET class_teacher_id = :teacher, school = '示例大学'
        WHERE user_id = :user_id
    """), {"teacher": class_teacher_id, "user_id": account.id})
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


def template_payload(**overrides):
    payload = {
        "name": "德国申请材料",
        "description": "通用材料清单",
        "school": "示例大学",
        "country": "德国",
        "items": ITEMS,
    }
    payload.update(overrides)
    return payload


def create_template(client, headers: dict, **overrides):
    return client.post("/api/v1/material-templates", json=template_payload(**overrides),
                       headers=headers)


def create_material(client, headers: dict, student_id: int, name: str):
    return client.post(f"/api/v1/students/{student_id}/materials",
                       json={"name": name, "required": True}, headers=headers)


def upload(client, headers: dict, material_id: int, *, name: str = "doc.pdf",
           data: bytes = b"content"):
    return client.post(
        f"/api/v1/materials/{material_id}/upload",
        files={"file": (name, data)}, headers=headers,
    )
