from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

TemplateStatus = Literal["active", "disabled"]


class MaterialTemplateItem(BaseModel):
    id: int
    name: str
    description: str | None = None
    required: bool = True
    format_hint: str | None = None
    sort_order: int


class MaterialTemplate(BaseModel):
    id: int
    name: str
    description: str | None = None
    school: str | None = None
    country: str | None = None
    source_file_id: int | None = None
    creator_id: int
    status: TemplateStatus
    create_time: datetime
    update_time: datetime
    items: list[MaterialTemplateItem] = Field(default_factory=list)


class MaterialTemplateList(BaseModel):
    items: list[MaterialTemplate]


class MaterialTemplateItemInput(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=500)
    required: bool = True
    format_hint: str | None = Field(default=None, max_length=200)


class MaterialTemplateCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    school: str | None = Field(default=None, max_length=128)
    country: str | None = Field(default=None, max_length=64)
    items: list[MaterialTemplateItemInput] = Field(min_length=1, max_length=50)


class MaterialTemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    school: str | None = Field(default=None, max_length=128)
    country: str | None = Field(default=None, max_length=64)
    # 传 items 即整体替换；不传则保持原条目不变。
    items: list[MaterialTemplateItemInput] | None = Field(default=None, max_length=50)


class MaterialTemplateExtractResult(BaseModel):
    items: list[MaterialTemplateItemInput]


class MaterialTemplateApplyRequest(BaseModel):
    student_ids: list[int] = Field(min_length=1, max_length=200)


class MaterialTemplateApplyStudent(BaseModel):
    student_id: int
    inserted: int = 0
    skipped: int = 0
    error: str | None = None


class MaterialTemplateApplyResult(BaseModel):
    students: list[MaterialTemplateApplyStudent]
    inserted_total: int
    skipped_total: int
