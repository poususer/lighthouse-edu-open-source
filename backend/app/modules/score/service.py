from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.score import repository
from app.modules.score.schemas import Score, ScoreCreateRequest, ScoreList, ScoreUpdateRequest
from app.modules.student_service import repository as student_repository
from app.modules.student_service import scopes

_CST = timezone(timedelta(hours=8), "Asia/Shanghai")


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _to_cst(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=_CST)
    return value.astimezone(_CST)


def _score_out(row) -> Score:
    data = dict(row)
    data["create_time"] = _to_cst(data["create_time"])
    return Score.model_validate(data)


def _require_staff(user: CurrentUser) -> None:
    if user.role_code == "student":
        raise scopes.forbidden("该操作仅限员工")


def _require_student_exists(db: Session, student_id: int):
    student = student_repository.student_by_id(db, student_id)
    if student is None:
        raise AppError("NOT_FOUND", 404, "学生不存在")
    return student


def _list(db: Session, conditions: list) -> ScoreList:
    rows = repository.list_scores(db, conditions)
    return ScoreList(
        items=[_score_out(row) for row in rows],
        total=repository.count_scores(db, conditions),
    )


def list_my_scores(db: Session, user: CurrentUser, semester: str | None) -> ScoreList:
    if user.role_code != "student":
        raise AppError("NOT_A_STUDENT", 403, "当前账号不是学生")
    student = student_repository.student_by_user(db, user.id)
    if student is None:
        raise AppError("NOT_A_STUDENT", 403, "未找到当前用户的学生档案")
    audit.record_read("student_score_list", student["id"])
    conditions = [repository.student_score.c.student_id == student["id"]]
    if semester is not None:
        conditions.append(repository.student_score.c.semester == semester)
    return _list(db, conditions)


def list_student_scores(
    db: Session, user: CurrentUser, student_id: int, semester: str | None,
) -> ScoreList:
    audit.record_read("student_score_list", student_id)
    _require_staff(user)
    _require_student_exists(db, student_id)
    scopes.ensure_student_scope(db, user, student_id)
    conditions = [repository.student_score.c.student_id == student_id]
    if semester is not None:
        conditions.append(repository.student_score.c.semester == semester)
    return _list(db, conditions)


def create_score(
    db: Session, user: CurrentUser, student_id: int, body: ScoreCreateRequest,
) -> Score:
    _require_staff(user)
    _require_student_exists(db, student_id)
    scopes.ensure_student_scope(db, user, student_id)
    if repository.find_score(db, student_id, body.course_name, body.semester) is not None:
        raise AppError("DUPLICATE_SCORE", 409, "该课程与学期已录入成绩")

    try:
        score_id = repository.insert_score(db, {
            "student_id": student_id,
            "course_name": body.course_name,
            "score": body.score,
            "semester": body.semester,
            "credit": body.credit,
            "recorded_by": user.id,
            "create_time": _now(),
        })
        db.commit()
    except IntegrityError:
        db.rollback()
        if repository.find_score(db, student_id, body.course_name, body.semester) is None:
            raise
        raise AppError("DUPLICATE_SCORE", 409, "该课程与学期已录入成绩") from None
    return _score_out(repository.get_score(db, score_id))


def update_score(
    db: Session, user: CurrentUser, score_id: int, body: ScoreUpdateRequest,
) -> Score:
    _require_staff(user)
    row = repository.get_score(db, score_id)
    if row is None:
        raise AppError("NOT_FOUND", 404, "成绩不存在")
    scopes.ensure_student_scope(db, user, row["student_id"])

    values = body.model_dump(exclude_unset=True)
    if "score" in values and values["score"] is None:
        raise AppError("INVALID_REQUEST", 400, "成绩不能为空")
    if not values:
        return _score_out(row)
    repository.update_score(db, score_id, values)
    db.commit()
    return _score_out(repository.get_score(db, score_id))


def internal_list_scores(
    db: Session, user: CurrentUser, student_id: int | None, semester: str | None,
) -> ScoreList:
    if user.role_code == "student":
        student = student_repository.student_by_user(db, user.id)
        if student is None:
            raise AppError("NOT_A_STUDENT", 403, "未找到当前用户的学生档案")
        if student_id is not None and student_id != student["id"]:
            raise scopes.forbidden()
        return list_my_scores(db, user, semester)
    if student_id is None:
        raise AppError("INVALID_REQUEST", 400, "请指定 student_id")
    return list_student_scores(db, user, student_id, semester)
