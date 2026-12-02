from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import get_current_user, require_admin
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.course import service
from app.modules.course.schemas import (
    Course, CoursePage, CourseRecommendation, CourseRecommendRequest, CourseUpdateRequest,
    CourseWriteRequest,
)
from app.modules.lead.agent import OptionalActor

router = APIRouter(prefix="/api/v1", route_class=ContractRoute)
Database = Annotated[Session, Depends(get_db)]
Admin = Annotated[CurrentUser, Depends(require_admin)]
_bearer = HTTPBearer(auto_error=False, scheme_name="bearerAuth")


def optional_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Database,
) -> CurrentUser | None:
    """公开读接口：无令牌按访客处理，带了令牌则识别员工以查看下架课程。"""
    if credentials is None:
        audit.set_visitor()
        return None
    return get_current_user(request, credentials, db)


OptionalUser = Annotated[CurrentUser | None, Depends(optional_user)]


@router.get("/courses", operation_id="listCourses", response_model=CoursePage,
            response_model_exclude_none=True)
def list_courses(
    db: Database,
    user: OptionalUser,
    category: str | None = None,
    keyword: str | None = None,
    status: int | None = Query(default=None, ge=0, le=1),
    sort: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> CoursePage:
    return service.list_courses(db, user, category=category, keyword=keyword, status=status,
                                sort=sort, page=page, page_size=page_size)


@router.get("/courses/{course_id}", operation_id="getCourse", response_model=Course,
            response_model_exclude_none=True)
def get_course(course_id: int, db: Database, user: OptionalUser) -> Course:
    return service.get_course(db, user, course_id)


@router.post("/admin/courses", operation_id="createCourse", status_code=201,
             response_model=Course, response_model_exclude_none=True)
def create_course(body: CourseWriteRequest, db: Database, user: Admin) -> Course:
    return service.create_course(db, body)


@router.patch("/admin/courses/{course_id}", operation_id="updateCourse",
              response_model=Course, response_model_exclude_none=True)
def update_course(course_id: int, body: CourseUpdateRequest, db: Database,
                  user: Admin) -> Course:
    return service.update_course(db, course_id, body)


@router.delete("/admin/courses/{course_id}", operation_id="deleteCourse", status_code=204)
def delete_course(course_id: int, db: Database, user: Admin) -> Response:
    service.delete_course(db, course_id)
    return Response(status_code=204)


@router.get("/internal/ai/courses", tags=["Internal"], operation_id="aiListCourses",
            response_model=CoursePage, response_model_exclude_none=True)
def ai_list_courses(db: Database, user: OptionalActor, category: str | None = None,
                    keyword: str | None = None) -> CoursePage:
    return service.list_courses(db, user, category=category, keyword=keyword, status=1,
                                page=1, page_size=50)


@router.post("/internal/ai/courses/recommend", tags=["Internal"], operation_id="aiRecommendCourses",
             response_model=list[CourseRecommendation], response_model_exclude_none=True)
def ai_recommend_courses(body: CourseRecommendRequest, db: Database,
                         user: OptionalActor) -> list[CourseRecommendation]:
    return service.recommend_courses(db, user, body)
