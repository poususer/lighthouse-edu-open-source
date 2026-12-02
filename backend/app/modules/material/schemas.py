from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

MaterialStatus = Literal["pending", "uploaded", "received", "returned", "void"]
MaterialOverviewStatus = Literal[
    "todo", "pending", "uploaded", "received", "returned", "all",
]


class StudentMaterial(BaseModel):
    id: int
    student_id: int
    progress_id: int | None = None
    name: str
    description: str | None = None
    required: bool = True
    status: MaterialStatus
    file_name: str | None = None
    upload_time: datetime | None = None
    reviewer_id: int | None = None
    review_time: datetime | None = None
    review_comment: str | None = None
    creator_id: int
    create_time: datetime
    update_time: datetime


class StudentMaterialList(BaseModel):
    items: list[StudentMaterial]
    can_manage: bool = False


class MaterialOverviewSummary(BaseModel):
    pending: int = 0
    uploaded: int = 0
    received: int = 0
    returned: int = 0


class MaterialOverviewItem(BaseModel):
    material_id: int
    student_id: int
    student_name: str
    name: str
    required: bool
    status: MaterialStatus
    file_name: str | None = None
    upload_time: datetime | None = None
    review_time: datetime | None = None
    review_comment: str | None = None
    update_time: datetime


class MaterialOverview(BaseModel):
    page: int
    page_size: int
    total: int
    summary: MaterialOverviewSummary
    items: list[MaterialOverviewItem]


class StudentMaterialCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    required: bool = True
    progress_id: int | None = None


class StudentMaterialUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    required: bool | None = None


class StudentMaterialReviewRequest(BaseModel):
    decision: Literal["received", "returned"]
    comment: str | None = Field(default=None, max_length=512)
