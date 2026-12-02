from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core import sorting
from app.core.errors import AppError
from app.modules.auth.schemas import CurrentUser
from app.modules.course import repository
from app.modules.course.schemas import (
    Course,
    CoursePage,
    CourseRecommendation,
    CourseRecommendRequest,
    CourseUpdateRequest,
    CourseWriteRequest,
)


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def _is_staff(user: CurrentUser | None) -> bool:
    return user is not None and user.user_type in ("employee", "admin")


def _not_found() -> AppError:
    return AppError("COURSE_NOT_FOUND", 404, "课程不存在")


def _course_out(row) -> Course:
    return Course.model_validate(dict(row))


def list_courses(
    db: Session,
    user: CurrentUser | None,
    *,
    category: str | None,
    keyword: str | None,
    status: int | None,
    page: int,
    page_size: int,
    sort: str | None = None,
) -> CoursePage:
    conditions = []
    if _is_staff(user):
        if status is not None:
            conditions.append(repository.course_project.c.status == status)
    else:
        conditions.append(repository.course_project.c.status == 1)
    if category is not None:
        conditions.append(repository.course_project.c.category == category)
    if keyword:
        conditions.append(repository.course_project.c.project_name.like(f"%{keyword}%"))

    total = repository.count_courses(db, conditions)
    order = sorting.parse_sort(sort, ("create_time", "price", "project_name"))
    rows = repository.list_courses(db, conditions, (page - 1) * page_size, page_size,
                                   sort=order)
    return CoursePage(page=page, page_size=page_size, total=total,
                      items=[_course_out(row) for row in rows])


def get_course(db: Session, user: CurrentUser | None, course_id: int) -> Course:
    row = repository.get_course(db, course_id)
    if row is None:
        raise _not_found()
    if row["status"] != 1 and not _is_staff(user):
        raise _not_found()
    return _course_out(row)


def create_course(db: Session, body: CourseWriteRequest) -> Course:
    values = body.model_dump(exclude_unset=True, exclude={"status"})
    now = _now()
    values.update(status=body.status if body.status is not None else 1,
                  create_time=now, update_time=now)
    course_id = repository.insert_course(db, values)
    db.commit()
    return _course_out(repository.get_course(db, course_id))


def update_course(db: Session, course_id: int, body: CourseUpdateRequest) -> Course:
    if repository.get_course(db, course_id) is None:
        raise _not_found()
    values = body.model_dump(exclude_unset=True)
    for field in ("project_name", "status"):
        if field in values and values[field] is None:
            raise AppError("INVALID_REQUEST", 400, "字段不能为空", {"field": field})
    values["update_time"] = _now()
    repository.update_course(db, course_id, values)
    db.commit()
    return _course_out(repository.get_course(db, course_id))


def delete_course(db: Session, course_id: int) -> None:
    if repository.get_course(db, course_id) is None:
        raise _not_found()
    repository.update_course(db, course_id, {"status": 0, "update_time": _now()})
    db.commit()


def _text_values(value: object):
    if isinstance(value, dict):
        for item in value.values():
            yield from _text_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from _text_values(item)
    elif isinstance(value, (str, int, float)) and not isinstance(value, bool):
        text = str(value).strip().casefold()
        if text:
            yield text


def _score_course(course: Course, background: dict, values: tuple[str, ...]) -> tuple[int, str]:
    raw = 0
    reasons = []
    tags = course.tags or []
    for key, alias, fields, points, reason in (
        ("intended_country", "意向国家", [course.category, course.description, *tags], 3, "意向国家与课程方向一致"),
        ("intended_major", "意向专业", [course.project_name, course.description, course.target_audience], 3, "意向专业与课程内容匹配"),
        ("education_level", "学历", [course.target_audience], 2, "学历符合课程面向人群"),
    ):
        terms = (*_text_values(background.get(key)), *_text_values(background.get(alias)))
        if any(term in field.casefold() for field in fields if field for term in terms):
            raw += points
            reasons.append(reason)

    budget = background.get("budget", background.get("预算"))
    if type(budget) in (int, float) and course.price is not None:
        price, budget = Decimal(str(course.price)), Decimal(str(budget))
        if price <= budget:
            raw += 2
            reasons.append("预算在范围内")
        elif price <= budget * Decimal("1.2"):
            raw += 1
            reasons.append("价格超出预算不超过 20%")

    matched = [tag for tag in dict.fromkeys(t.strip().casefold() for t in tags)
               if tag and any(tag in value for value in values)]
    if matched:
        raw += min(len(matched), 3)
        reasons.append("匹配课程标签「" + "、".join(matched[:3]) + "」")
    return raw, "；".join(reasons) or "暂无明显匹配点，按在架课程排序推荐"


def recommend_courses(db: Session, user: CurrentUser | None,
                      body: CourseRecommendRequest) -> list[CourseRecommendation]:
    candidates = list_courses(db, user, category=None, keyword=None, status=1, page=1, page_size=200)
    values = tuple(_text_values(body.background))
    ranked = []
    for course in candidates.items:
        raw, reason = _score_course(course, body.background, values)
        ranked.append((raw, course, reason))
    ranked.sort(key=lambda item: (-item[0], item[1].id))
    highest = ranked[0][0] if ranked else 0
    return [CourseRecommendation(course=course, score=raw / highest if highest else 0, reason=reason)
            for raw, course, reason in ranked[:max(0, min(body.limit, 10))]]
