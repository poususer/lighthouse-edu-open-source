from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.deadline_template import service
from app.modules.deadline_template.schemas import (
    DeadlineTemplate,
    DeadlineTemplateApplyRequest,
    DeadlineTemplateApplyResult,
    DeadlineTemplateCreateRequest,
    DeadlineTemplateExtractResult,
    DeadlineTemplateList,
    DeadlineTemplateUpdateRequest,
)

router = APIRouter(route_class=ContractRoute)
public = APIRouter(prefix="/api/v1", tags=["DeadlineTemplate"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@public.get("/deadline-templates", operation_id="listDeadlineTemplates",
            response_model=DeadlineTemplateList, response_model_exclude_none=True)
def list_deadline_templates(db: Database, user: Authenticated) -> DeadlineTemplateList:
    return service.list_templates(db, user)


@public.post("/deadline-templates/extract", operation_id="extractDeadlineTemplate",
             response_model=DeadlineTemplateExtractResult, response_model_exclude_none=True)
def extract_deadline_template(
    file: UploadFile, db: Database, user: Authenticated,
) -> DeadlineTemplateExtractResult:
    return service.extract_template(db, user, file)


@public.get("/deadline-templates/{template_id}", operation_id="getDeadlineTemplate",
            response_model=DeadlineTemplate, response_model_exclude_none=True)
def get_deadline_template(
    template_id: int, db: Database, user: Authenticated,
) -> DeadlineTemplate:
    return service.get_template(db, user, template_id)


@public.post("/deadline-templates", operation_id="createDeadlineTemplate", status_code=201,
             response_model=DeadlineTemplate, response_model_exclude_none=True)
def create_deadline_template(
    body: DeadlineTemplateCreateRequest, db: Database, user: Authenticated,
) -> DeadlineTemplate:
    return service.create_template(db, user, body)


@public.patch("/deadline-templates/{template_id}", operation_id="updateDeadlineTemplate",
              response_model=DeadlineTemplate, response_model_exclude_none=True)
def update_deadline_template(
    template_id: int,
    body: DeadlineTemplateUpdateRequest,
    db: Database,
    user: Authenticated,
) -> DeadlineTemplate:
    return service.update_template(db, user, template_id, body)


@public.delete("/deadline-templates/{template_id}", operation_id="deleteDeadlineTemplate",
               status_code=204)
def delete_deadline_template(
    template_id: int, db: Database, user: Authenticated,
) -> None:
    service.delete_template(db, user, template_id)


@public.post("/deadline-templates/{template_id}/apply", operation_id="applyDeadlineTemplate",
             response_model=DeadlineTemplateApplyResult, response_model_exclude_none=True)
def apply_deadline_template(
    template_id: int,
    body: DeadlineTemplateApplyRequest,
    db: Database,
    user: Authenticated,
) -> DeadlineTemplateApplyResult:
    return service.apply_template(db, user, template_id, body)


router.include_router(public)
