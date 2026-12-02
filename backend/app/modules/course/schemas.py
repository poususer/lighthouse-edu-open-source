from typing import Literal

from pydantic import BaseModel, Field

CourseStatus = Literal[0, 1]


class Course(BaseModel):
    id: int
    project_name: str
    category: str | None = None
    description: str | None = None
    target_audience: str | None = None
    price: float | None = None
    duration: str | None = None
    tags: list[str] | None = None
    status: CourseStatus


class CoursePage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[Course]


class CourseWriteRequest(BaseModel):
    project_name: str = Field(min_length=1)
    category: str | None = None
    description: str | None = None
    target_audience: str | None = None
    price: float | None = Field(default=None, ge=0)
    duration: str | None = None
    tags: list[str] | None = None
    status: CourseStatus | None = None


class CourseUpdateRequest(BaseModel):
    project_name: str | None = Field(default=None, min_length=1)
    category: str | None = None
    description: str | None = None
    target_audience: str | None = None
    price: float | None = Field(default=None, ge=0)
    duration: str | None = None
    tags: list[str] | None = None
    status: CourseStatus | None = None


class CourseRecommendRequest(BaseModel):
    background: dict[str, object]
    limit: int = 3


class CourseRecommendation(BaseModel):
    course: Course
    score: float
    reason: str
