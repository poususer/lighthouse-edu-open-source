from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Match = Literal["matched", "partial", "not_matched"]
DecisionSource = Literal["hybrid", "rule_fallback"]


class Evaluate(BaseModel):
    source_type: Literal["text", "file"]
    content: str | None = Field(default=None, max_length=65000)
    file_id: str | None = None
    product_line: str | None = None
    lead_id: int | None = Field(default=None, description="从线索发起研判时回写该线索")


class ExtractedRequest(BaseModel):
    raw_text: str = Field(max_length=65000)
    extracted: dict
    product_line: str | None = None


class ProfileCandidate(BaseModel):
    product_line: str
    rule_name: str | None = None
    rule_score: float
    llm_score: float | None = None
    final_score: float
    eligible: bool
    vetoed: bool
    gates_passed: bool
    requires_human_review: bool


class Profile(BaseModel):
    id: int
    source_id: int | None = None
    customer_name: str | None = None
    contact_info: str | None = None
    background_info: dict | None = None
    match_result: Match
    matched_product: str | None = None
    match_score: float | None = None
    match_reason: str | None = None
    matched_rules: list[str] = Field(default_factory=list)
    recommended_programs: list[str] | None = None
    rule_score: float | None = None
    llm_score: float | None = None
    llm_confidence: float | None = None
    decision_source: DecisionSource | None = None
    requires_human_review: bool = False
    evidence: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    candidates: list[ProfileCandidate] = Field(default_factory=list)
    create_time: datetime | None = None


class ProfilePage(BaseModel):
    page: int
    page_size: int
    total: int
    items: list[Profile]
