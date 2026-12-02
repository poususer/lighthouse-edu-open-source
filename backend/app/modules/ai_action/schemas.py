from typing import Any, Literal

from pydantic import BaseModel, Field


class ActionPrepareRequest(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)
    chat_session_id: str | None = Field(default=None, max_length=64)


class MissingField(BaseModel):
    name: str
    label: str
    question: str


class ActionPrepareResponse(BaseModel):
    status: Literal["needs_input", "ready", "completed"]
    action: str
    missing_fields: list[MissingField] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    normalized_parameters: dict[str, Any] = Field(default_factory=dict)
    confirmation_text: str | None = None
    action_token: str | None = None
    result: Any = None


class ActionExecuteRequest(BaseModel):
    action_token: str = Field(min_length=1)
    confirmed: bool = False


class ActionExecuteResponse(BaseModel):
    status: Literal["completed"] = "completed"
    action: str
    created: bool
    message: str
    result: Any
