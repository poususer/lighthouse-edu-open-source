from sqlalchemy import text
from sqlalchemy.orm import Session

# uk_username / sys_user.PRIMARY, then sys_role.PRIMARY and student_info.uk_user_id.
_USER = """
SELECT u.id, u.username, u.real_name, u.user_type, u.department, u.status,
       u.password_hash, u.must_change_password, r.role_code, s.id AS student_id
FROM sys_user u
LEFT JOIN sys_role r ON r.id = u.role_id AND r.status = 1
LEFT JOIN student_info s ON s.user_id = u.id AND u.user_type = 'student'
"""


def by_username(db: Session, username: str):
    return db.execute(text(_USER + " WHERE u.username = :name"), {"name": username}).mappings().one_or_none()


def by_id(db: Session, user_id: int):
    return db.execute(text(_USER + " WHERE u.id = :id"), {"id": user_id}).mappings().one_or_none()


def replace_password(db: Session, user_id: int, previous: str, new_hash: str) -> bool:
    updated = db.execute(text("""
        UPDATE sys_user SET password_hash = :new_hash, must_change_password = 0
        WHERE id = :id AND password_hash = :previous AND status = 'normal'
    """), {"id": user_id, "previous": previous, "new_hash": new_hash})
    db.commit()
    return updated.rowcount == 1


def contact_by_id(db: Session, user_id: int) -> str | None:
    return db.execute(
        text("SELECT contact_info FROM sys_user WHERE id = :id"),
        {"id": user_id},
    ).scalar_one_or_none()


def replace_contact(db: Session, user_id: int, contact_info: str) -> bool:
    updated = db.execute(text("""
        UPDATE sys_user SET contact_info = :contact_info
        WHERE id = :id AND status = 'normal'
    """), {"id": user_id, "contact_info": contact_info})
    db.commit()
    return updated.rowcount == 1
