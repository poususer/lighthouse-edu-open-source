from datetime import datetime

from pydantic import BaseModel, Field


class ScoreCreateRequest(BaseModel):
    course_name: str = Field(min_length=1, max_length=128)
    score: float = Field(ge=0, le=100)
    semester: str = Field(min_length=1, max_length=32)
    credit: float | None = Field(default=None, ge=0, le=20)


class ScoreUpdateRequest(BaseModel):
    score: float | None = Field(default=None, ge=0, le=100)
    credit: float | None = Field(default=None, ge=0, le=20)


class Score(BaseModel):
    id: int
    student_id: int
    course_name: str
    score: float
    semester: str
    credit: float | None = None
    recorded_by: int | None = None
    create_time: datetime


class ScoreList(BaseModel):
    items: list[Score]
    total: int
