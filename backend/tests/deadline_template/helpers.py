from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.factories import make_user

ITEMS = [
    {
        "title": "提交网申",
        "deadline_type": "application",
        "description": "完成申请表与申请费",
        "offset_days": -30,
        "reminder_enabled": True,
        "reminder_days": [7, 3, 1],
    },
    {
        "title": "签证材料",
        "deadline_type": "visa",
        "description": "提交签证所需材料",
        "offset_days": -7,
        "reminder_enabled": True,
        "reminder_days": [3, 1],
    },
    {
        "title": "开学报到",
        "deadline_type": "other",
        "description": "按学校要求报到",
        "offset_days": 0,
        "reminder_enabled": False,
        "reminder_days": [7, 3, 1],
    },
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
        text("SELECT id FROM student_info WHERE user_id = :user_id"),
        {"user_id": account.id},
    ).scalar_one()
    return account, student_id


def template_payload(**overrides):
    payload = {
        "name": "新加坡本科入学节点",
        "description": "入学前后关键节点",
        "school": "示例大学",
        "country": "新加坡",
        "items": ITEMS,
    }
    payload.update(overrides)
    return payload


def create_template(client, headers: dict, **overrides):
    return client.post(
        "/api/v1/deadline-templates",
        json=template_payload(**overrides),
        headers=headers,
    )


def apply(client, headers, template_id, student_ids, base_date="2026-09-01"):
    return client.post(
        f"/api/v1/deadline-templates/{template_id}/apply",
        headers=headers,
        json={"student_ids": student_ids, "base_date": base_date},
    )
