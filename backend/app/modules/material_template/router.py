from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.material_template import service
from app.modules.material_template.schemas import (
    MaterialTemplate,
    MaterialTemplateApplyRequest,
    MaterialTemplateApplyResult,
    MaterialTemplateCreateRequest,
    MaterialTemplateExtractResult,
    MaterialTemplateList,
    MaterialTemplateUpdateRequest,
)

router = APIRouter(route_class=ContractRoute)
public = APIRouter(prefix="/api/v1", tags=["MaterialTemplate"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@public.get("/material-templates", operation_id="listMaterialTemplates",
            response_model=MaterialTemplateList, response_model_exclude_none=True)
def list_material_templates(db: Database, user: Authenticated) -> MaterialTemplateList:
    return service.list_templates(db, user)


@public.post("/material-templates/extract", operation_id="extractMaterialTemplate",
             response_model=MaterialTemplateExtractResult, response_model_exclude_none=True)
def extract_material_template(
    file: UploadFile, db: Database, user: Authenticated,
) -> MaterialTemplateExtractResult:
    return service.extract_template(db, user, file)


@public.get("/material-templates/{template_id}", operation_id="getMaterialTemplate",
            response_model=MaterialTemplate, response_model_exclude_none=True)
def get_material_template(
    template_id: int, db: Database, user: Authenticated,
) -> MaterialTemplate:
    return service.get_template(db, user, template_id)


@public.post("/material-templates", operation_id="createMaterialTemplate", status_code=201,
             response_model=MaterialTemplate, response_model_exclude_none=True)
def create_material_template(
    body: MaterialTemplateCreateRequest, db: Database, user: Authenticated,
) -> MaterialTemplate:
    return service.create_template(db, user, body)


@public.patch("/material-templates/{template_id}", operation_id="updateMaterialTemplate",
              response_model=MaterialTemplate, response_model_exclude_none=True)
def update_material_template(
    template_id: int, body: MaterialTemplateUpdateRequest, db: Database, user: Authenticated,
) -> MaterialTemplate:
    return service.update_template(db, user, template_id, body)


@public.delete("/material-templates/{template_id}", operation_id="deleteMaterialTemplate",
               status_code=204)
def delete_material_template(
    template_id: int, db: Database, user: Authenticated,
) -> None:
    service.delete_template(db, user, template_id)


@public.post("/material-templates/{template_id}/apply", operation_id="applyMaterialTemplate",
             response_model=MaterialTemplateApplyResult, response_model_exclude_none=True)
def apply_material_template(
    template_id: int, body: MaterialTemplateApplyRequest, db: Database, user: Authenticated,
) -> MaterialTemplateApplyResult:
    return service.apply_template(db, user, template_id, body)


router.include_router(public)
