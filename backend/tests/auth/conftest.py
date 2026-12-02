import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.deps import require_admin
from app.core.errors import AppError, handle_app_error
from app.main import app


@pytest.fixture(autouse=True)
def auth_schema(db_engine):
    with db_engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE sys_user ADD COLUMN contact_info TEXT")


@pytest.fixture
def role_client(client):
    probe = FastAPI()
    probe.add_exception_handler(AppError, handle_app_error)
    probe.dependency_overrides.update(app.dependency_overrides)

    @probe.get("/admin-probe")
    def admin_only(user=Depends(require_admin)):
        return user.id

    with TestClient(probe) as test_client:
        yield test_client
