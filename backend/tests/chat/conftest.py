from datetime import datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core import audit
from app.core.config import get_settings
from app.core.errors import AppError, handle_app_error
from app.db.session import get_db
from app.modules.audit.models import metadata as audit_metadata
from app.modules.chat import repository
from app.modules.chat.router import router

JWT_SECRET = "test-jwt-secret-0123456789abcdef-0123"
SERVICE_TOKEN = "test-service-token"


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    repository.metadata.create_all(engine)
    audit_metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture()
def client(db, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", JWT_SECRET)
    monkeypatch.setenv("AI_SERVICE_TOKEN", SERVICE_TOKEN)
    get_settings.cache_clear()

    app = FastAPI()
    app.add_exception_handler(AppError, handle_app_error)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db

    @app.middleware("http")
    async def audit_requests(request: Request, call_next):
        audit.begin_request(request)
        audit.bind_engine(db.get_bind())
        try:
            response = await call_next(request)
            if response.status_code >= 400:
                audit.mark_failure(f"HTTP_{response.status_code}")
            return response
        except Exception:
            audit.mark_failure("UNHANDLED")
            raise
        finally:
            route = request.scope.get("route")
            audit.finish_request(getattr(route, "operation_id", None))

    with TestClient(app) as test_client:
        yield test_client

    get_settings.cache_clear()


@pytest.fixture()
def headers():
    return {"X-Service-Token": SERVICE_TOKEN}


def chat_token(user_id: int, *, expires_in: timedelta = timedelta(minutes=5), purpose: str = "chat") -> str:
    payload = {
        "sub": str(user_id),
        "purpose": purpose,
        "exp": datetime.now() + expires_in,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def add_user(
    db: Session,
    *,
    user_id: int,
    user_type: str = "student",
    real_name: str = "测试用户",
    status: str = "normal",
    role_id: int | None = None,
    department: str | None = None,
) -> None:
    db.execute(
        insert(repository.sys_user).values(
            id=user_id,
            real_name=real_name,
            user_type=user_type,
            role_id=role_id,
            department=department,
            status=status,
        )
    )
    db.commit()


def add_role(db: Session, *, role_id: int, role_code: str, role_name: str) -> None:
    db.execute(
        insert(repository.sys_role).values(id=role_id, role_code=role_code, role_name=role_name)
    )
    db.commit()


def add_student_profile(
    db: Session,
    *,
    student_id: int,
    user_id: int,
    student_no: str = "S001",
    class_teacher_id: int | None = None,
) -> None:
    db.execute(
        insert(repository.student_info).values(
            id=student_id,
            user_id=user_id,
            student_no=student_no,
            school="示例大学",
            major="计算机",
            grade="2026",
            abroad_country="新加坡",
            class_teacher_id=class_teacher_id,
            status="active",
        )
    )
    db.commit()
