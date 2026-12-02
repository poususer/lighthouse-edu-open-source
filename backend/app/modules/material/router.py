from typing import Annotated

from fastapi import APIRouter, Depends, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.material import service
from app.modules.material.schemas import (
    MaterialOverview,
    MaterialOverviewStatus,
    StudentMaterial,
    StudentMaterialCreateRequest,
    StudentMaterialList,
    StudentMaterialReviewRequest,
    StudentMaterialUpdateRequest,
)

router = APIRouter(route_class=ContractRoute)
public = APIRouter(prefix="/api/v1", tags=["Material"], route_class=ContractRoute)

Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[CurrentUser, Depends(get_current_user)]


@public.get("/students/me/materials", operation_id="listMyMaterials",
            response_model=StudentMaterialList, response_model_exclude_none=True)
def list_my_materials(db: Database, user: Authenticated) -> StudentMaterialList:
    return service.list_my_materials(db, user)


@public.get("/students/{student_id}/materials", operation_id="listStudentMaterials",
            response_model=StudentMaterialList, response_model_exclude_none=True)
def list_student_materials(
    student_id: int, db: Database, user: Authenticated,
) -> StudentMaterialList:
    return service.list_student_materials(db, user, student_id)


@public.get("/materials/overview", operation_id="getMaterialOverview",
            response_model=MaterialOverview, response_model_exclude_none=True)
def get_material_overview(
    db: Database,
    user: Authenticated,
    status: MaterialOverviewStatus = "todo",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> MaterialOverview:
    return service.get_material_overview(
        db, user, status=status, page=page, page_size=page_size,
    )


@public.post("/students/{student_id}/materials", operation_id="createStudentMaterial",
             status_code=201, response_model=StudentMaterial, response_model_exclude_none=True)
def create_student_material(
    student_id: int, body: StudentMaterialCreateRequest, db: Database, user: Authenticated,
) -> StudentMaterial:
    return service.create_material(db, user, student_id, body)


@public.patch("/materials/{material_id}", operation_id="updateMaterial",
              response_model=StudentMaterial, response_model_exclude_none=True)
def update_material(
    material_id: int, body: StudentMaterialUpdateRequest, db: Database, user: Authenticated,
) -> StudentMaterial:
    return service.update_material(db, user, material_id, body)


@public.post("/materials/{material_id}/void", operation_id="voidMaterial",
             response_model=StudentMaterial, response_model_exclude_none=True)
def void_material(material_id: int, db: Database, user: Authenticated) -> StudentMaterial:
    return service.void_material(db, user, material_id)


@public.post("/materials/{material_id}/review", operation_id="reviewMaterial",
             response_model=StudentMaterial, response_model_exclude_none=True)
def review_material(
    material_id: int, body: StudentMaterialReviewRequest, db: Database, user: Authenticated,
) -> StudentMaterial:
    return service.review_material(db, user, material_id, body)


@public.delete("/materials/{material_id}", operation_id="deleteMaterial", status_code=204)
def delete_material(material_id: int, db: Database, user: Authenticated) -> None:
    service.delete_material(db, user, material_id)


@public.post("/materials/{material_id}/upload", operation_id="uploadMaterialFile",
             response_model=StudentMaterial, response_model_exclude_none=True)
def upload_material_file(
    material_id: int, file: UploadFile, db: Database, user: Authenticated,
) -> StudentMaterial:
    return service.upload_material(db, user, material_id, file)


@public.get("/materials/{material_id}/file", operation_id="downloadMaterialFile",
            response_class=FileResponse,
            responses={200: {"content": {"application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}}}}})
def download_material_file(
    material_id: int, db: Database, user: Authenticated,
) -> FileResponse:
    row, path = service.material_file(db, user, material_id)
    return FileResponse(
        path, filename=row["original_name"], media_type=row["content_type"]
    )


router.include_router(public)
