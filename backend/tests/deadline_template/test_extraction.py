import json

import httpx
import pytest

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.deadline_template import extraction
from tests.deadline_template.helpers import login, make_member


def test_items_accepts_array_and_normalizes_fields():
    result = extraction.items([
        {
            "title": " 签证 ",
            "deadline_type": "visa",
            "offset_days": "-30",
            "reminder_enabled": False,
            "reminder_days": [7, 3, 1, 999],
        },
        {"deadline_type": "paper"},
    ])
    assert [item["title"] for item in result] == ["签证"]
    assert result[0]["offset_days"] == -30
    assert result[0]["reminder_enabled"] is False
    assert result[0]["reminder_days"] == [7, 3, 1]


def test_items_strips_code_fence_and_rejects_invalid():
    result = extraction.items('```json\n[{"title":"选课","deadline_type":"选课","offset_days":7}]\n```')
    assert result[0]["deadline_type"] == "other"
    with pytest.raises(AppError) as exc:
        extraction.items("[]")
    assert exc.value.code == "EXTRACTION_UNAVAILABLE"


def test_workflow_wire_protocol(tmp_path, monkeypatch):
    monkeypatch.setenv("DIFY_BASE_URL", "http://dify.test")
    monkeypatch.setenv("DIFY_APP_KEY_DEADLINE_TEMPLATE", "test-key")
    get_settings.cache_clear()
    path = tmp_path / "timeline.pdf"
    path.write_bytes(b"sample-document")
    seen = []

    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/v1/parameters":
            return httpx.Response(200, json={
                "user_input_form": [{"file": {"variable": "document"}}],
            })
        if request.url.path == "/v1/files/upload":
            assert b"sample-document" in request.content
            return httpx.Response(201, json={"id": "uploaded-file-id"})
        payload = json.loads(request.content)
        assert payload["inputs"] == {
            "document": {
                "type": "document",
                "transfer_method": "local_file",
                "upload_file_id": "uploaded-file-id",
            }
        }
        return httpx.Response(200, json={"data": {
            "status": "succeeded",
            "outputs": {"extracted": json.dumps([
                {"title": "签证材料", "deadline_type": "visa", "offset_days": -30},
                {"title": "开学报到", "deadline_type": "other", "offset_days": 0},
            ], ensure_ascii=False)},
        }})

    real_client = httpx.Client
    monkeypatch.setattr(
        extraction.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs),
    )
    result = extraction.workflow(1, path)
    assert [item["title"] for item in result] == ["签证材料", "开学报到"]
    assert result[0]["offset_days"] == -30
    assert seen == ["/v1/parameters", "/v1/files/upload", "/v1/workflows/run"]
    get_settings.cache_clear()


def test_workflow_missing_config_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.delenv("DIFY_BASE_URL", raising=False)
    monkeypatch.delenv("DIFY_APP_KEY_DEADLINE_TEMPLATE", raising=False)
    get_settings.cache_clear()
    path = tmp_path / "timeline.pdf"
    path.write_bytes(b"x")
    with pytest.raises(AppError) as exc:
        extraction.workflow(1, path)
    assert exc.value.code == "EXTRACTION_UNAVAILABLE" and exc.value.http_status == 503
    get_settings.cache_clear()


def test_extract_endpoint_returns_preview(client, db, monkeypatch):
    headers = login(client, make_member(db, role="employee"))
    monkeypatch.setattr(
        "app.modules.deadline_template.service.extraction.workflow",
        lambda user_id, path: [{
            "title": "签证材料",
            "deadline_type": "visa",
            "description": None,
            "offset_days": -30,
            "reminder_enabled": True,
            "reminder_days": [7, 3, 1],
        }],
    )
    response = client.post(
        "/api/v1/deadline-templates/extract",
        headers=headers,
        files={"file": ("timeline.pdf", b"bytes")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["title"] == "签证材料"
    assert response.json()["items"][0]["offset_days"] == -30


def test_extract_endpoint_rejects_unsupported_file(client, db):
    headers = login(client, make_member(db, role="employee"))
    response = client.post(
        "/api/v1/deadline-templates/extract",
        headers=headers,
        files={"file": ("payload.exe", b"bytes")},
    )
    assert response.status_code == 415
