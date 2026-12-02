from sqlalchemy import literal, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.student_service import repository


def forbidden(message: str = "无权访问该学生数据") -> AppError:
    return AppError("FORBIDDEN", 403, message, {"required_role": "team_leader"})


def student_ids_for(user: CurrentUser):
    """Return the staff scope as a student_info.id subquery, or None for all."""
    if user.role_code == "admin":
        return None
    if user.role_code == "manager":
        return repository.department_student_ids(user.department)
    if user.role_code == "team_leader":
        return repository.class_student_ids(user.id)
    return repository.handler_student_ids(user.id).union(
        repository.class_student_ids(user.id),
    )


def ensure_student_scope(db: Session, user: CurrentUser, student_id: int) -> None:
    visible = student_ids_for(user)
    if visible is not None and not db.scalar(select(literal(student_id).in_(visible))):
        raise forbidden()
