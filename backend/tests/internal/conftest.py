import secrets

import pytest

from app.core.config import get_settings


@pytest.fixture
def service_headers(monkeypatch):
    token = secrets.token_hex(24)
    monkeypatch.setenv("AI_SERVICE_TOKEN", token)
    get_settings.cache_clear()
    return {"X-Service-Token": token}
