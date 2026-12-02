from typing import Any, Literal

from pydantic import BaseModel, Field


class Parameter(BaseModel):
    name: str
    type: Literal['string', 'integer', 'date']
    required: bool = True


class QueryTemplate(BaseModel):
    query_key: str
    name: str
    description: str
    params: list[Parameter]


class QueryRunRequest(BaseModel):
    query_key: str | None = None
    question: str | None = Field(default=None, max_length=2000)
    params: dict[str, Any] = Field(default_factory=dict)


class QueryResult(BaseModel):
    query_key: str | None = None
    generated_sql: str | None = None
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    duration_ms: int
    nl2sql_used: bool
