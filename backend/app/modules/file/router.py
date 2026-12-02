from fastapi import APIRouter, Depends, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import get_current_user
from app.core.errors import ContractRoute
from app.db.session import get_db
from app.modules.auth.schemas import CurrentUser
from app.modules.file import service

router = APIRouter(prefix="/api/v1/files", tags=["Profile"], route_class=ContractRoute)


@router.post("", operation_id="uploadFile", response_model=service.FileRef, status_code=201)
def upload(file: UploadFile, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return service.upload(db, user, file)


@router.get("/{file_id}", operation_id="downloadFile", response_class=FileResponse,
            responses={200: {"content": {"application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}}}}})
def download(file_id: str, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    audit.record_read("uploaded_file", file_id)
    row, path = service.accessible(db, user, file_id)
    return FileResponse(path, filename=row["original_name"], media_type=row['content_type'])
