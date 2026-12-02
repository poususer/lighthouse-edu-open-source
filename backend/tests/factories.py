from dataclasses import dataclass
from secrets import token_hex

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import hash_password


@dataclass(frozen=True)
class TestAccount:
    id: int
    username: str
    password: str


def make_user(db: Session, *, role: str, status: str = "normal",
              contact_info: str | None = None) -> TestAccount:
    username = f"{role}-{token_hex(4)}"
    password = token_hex(16)
    user_type = role if role in {"student", "admin"} else "employee"
    result = db.execute(text("""
        INSERT INTO sys_user
            (username, real_name, user_type, role_id, status, department, password_hash)
        VALUES (:name, :name, :type, (SELECT id FROM sys_role WHERE role_code = :role),
                :status, :department, :password_hash)
    """), {"name": username, "type": user_type, "role": role, "status": status,
           "department": "教务", "password_hash": hash_password(password)})
    user_id = result.lastrowid
    if contact_info is not None:
        db.execute(text("UPDATE sys_user SET contact_info = :info WHERE id = :id"),
                   {"info": contact_info, "id": user_id})
    if role == "student":
        db.execute(text("INSERT INTO student_info (user_id) VALUES (:id)"), {"id": user_id})
    db.commit()
    return TestAccount(user_id, username, password)
