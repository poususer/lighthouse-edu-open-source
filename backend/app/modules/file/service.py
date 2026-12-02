from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.file import repository

TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".jpg": "image/jpeg", ".png": "image/png",
}
LIMIT = 10 * 1024 * 1024


class FileRef(BaseModel):
    file_id: str
    original_name: str
    content_type: str
    size: int
    url: str


def upload(db, user, file: UploadFile, *, commit: bool = True):
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in TYPES:
        raise AppError("UNSUPPORTED_FILE_TYPE", 415, "不支持的文件类型")
    if len(name) > 255 or any(ord(c) < 32 for c in name):
        raise AppError("INVALID_REQUEST", 400, "文件名无效")
    if file.size is not None and file.size > LIMIT:
        raise AppError("FILE_TOO_LARGE", 413, "文件超过 10 MB")
    root = Path(get_settings().upload_dir)
    root.mkdir(parents=True, exist_ok=True)
    key = str(uuid4())
    path = root / (key + suffix)
    size = 0
    target = path.open('xb')
    try:
        with target:
            while chunk := file.file.read(64 * 1024):
                size += len(chunk)
                if size > LIMIT:
                    raise AppError("FILE_TOO_LARGE", 413, "文件超过 10 MB")
                target.write(chunk)
        repository.save(db, dict(file_key=key, original_name=name, content_type=TYPES[suffix],
                                 size=size, rel_path=path.name, uploader_id=user.id), commit=commit)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return FileRef(file_id=key, original_name=name, content_type=TYPES[suffix], size=size,
                   url=f"/api/v1/files/{key}")


def accessible(db, user, key):
    row = repository.find(db, key)
    if row is None:
        raise AppError("NOT_FOUND", 404, "文件不存在")
    # 被学生材料引用的文件必须按材料权限判定，不能因「同部门」放行。
    # 函数内导入，避免 file <-> material 的模块级循环引用。
    from app.modules.material import repository as material_repository
    from app.modules.material import service as material_service

    material = material_repository.material_by_file_key(db, key)
    if material is not None:
        material_service.ensure_file_access(db, user, material)
    else:
        same_team = user.role_code == "manager" and user.department and user.department == row['department']
        if row['uploader_id'] != user.id and user.role_code != "admin" and not same_team:
            raise AppError("FORBIDDEN", 403, "无权读取该文件")
    root = Path(get_settings().upload_dir).resolve()
    path = (root / row['rel_path']).resolve()
    if path.parent != root or not path.is_file():
        raise AppError("NOT_FOUND", 404, "文件不存在")
    return row, path
