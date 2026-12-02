import json

import httpx
import pytest

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.material_template import extraction
from tests.material_template.helpers import login, make_member


def test_items_accepts_array_and_drops_missing_names():
    result = extraction.items('[{"name":"护照"},{"description":"无名称"},{"name":"  "}]')
    assert [item["name"] for item in result] == ["护照"]


def test_items_strips_code_fence_and_coerces_required():
    result = extraction.items('```json\n[{"name":"成绩单","required":"true"}]\n```')
    assert result[0]["required"] is False


def test_items_truncates_long_fields():
    result = extraction.items([{
        "name": "名" * 300,
        "description": "说" * 600,
        "format_hint": "格" * 300,
    }])
    assert len(result[0]["name"]) == 255
    assert len(result[0]["description"]) == 500
    assert len(result[0]["format_hint"]) == 200


def test_items_rejects_non_array_empty_and_over_limit():
    for value in ('{"a":1}', "[]", [{"description": "没有名称"}]):
        with pytest.raises(AppError) as exc:
            extraction.items(value)
        assert exc.value.code == "EXTRACTION_UNAVAILABLE"
        assert exc.value.http_status == 503
    with pytest.raises(AppError) as exc:
        extraction.items([{"name": f"材料{i}"} for i in range(51)])
    assert exc.value.code == "EXTRACTION_UNAVAILABLE"


def test_workflow_wire_protocol(tmp_path, monkeypatch):
    monkeypatch.setenv("DIFY_BASE_URL", "http://dify.test")
    monkeypatch.setenv("DIFY_APP_KEY_MATERIAL_TEMPLATE", "test-key")
    get_settings.cache_clear()
    path = tmp_path / "requirements.pdf"
    path.write_bytes(b"sample-document")
    seen = []

    def handle(request):
        seen.append(request.url.path)
        if request.url.path == "/v1/parameters":
            return httpx.Response(200, json={"user_input_form": [{"file": {"variable": "document"}}]})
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
                {"name": "护照", "description": "首页", "required": True, "format_hint": "PDF"},
                {"name": "成绩单", "required": False},
            ], ensure_ascii=False)},
        }})

    real_client = httpx.Client
    monkeypatch.setattr(
        extraction.httpx, "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs),
    )
    result = extraction.workflow(1, path)
    assert [item["name"] for item in result] == ["护照", "成绩单"]
    assert result[0]["format_hint"] == "PDF"
    assert seen == ["/v1/parameters", "/v1/files/upload", "/v1/workflows/run"]
    get_settings.cache_clear()


def test_workflow_missing_config_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.delenv("DIFY_BASE_URL", raising=False)
    monkeypatch.delenv("DIFY_APP_KEY_MATERIAL_TEMPLATE", raising=False)
    get_settings.cache_clear()
    path = tmp_path / "requirements.pdf"
    path.write_bytes(b"x")
    with pytest.raises(AppError) as exc:
        extraction.workflow(1, path)
    assert exc.value.code == "EXTRACTION_UNAVAILABLE" and exc.value.http_status == 503
    get_settings.cache_clear()


def test_workflow_http_error_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("DIFY_BASE_URL", "http://dify.test")
    monkeypatch.setenv("DIFY_APP_KEY_MATERIAL_TEMPLATE", "test-key")
    get_settings.cache_clear()
    path = tmp_path / "requirements.pdf"
    path.write_bytes(b"x")

    def handle(request):
        return httpx.Response(500, json={"message": "boom"})

    real_client = httpx.Client
    monkeypatch.setattr(
        extraction.httpx, "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs),
    )
    with pytest.raises(AppError) as exc:
        extraction.workflow(1, path)
    assert exc.value.code == "EXTRACTION_UNAVAILABLE"
    get_settings.cache_clear()


def test_extract_endpoint_returns_preview(client, db, monkeypatch):
    employee = make_member(db, role="employee")
    headers = login(client, employee)
    monkeypatch.setattr(
        "app.modules.material_template.service.extraction.workflow",
        lambda user_id, path: [
            {"name": "护照", "description": None, "required": True, "format_hint": "PDF"},
        ],
    )
    response = client.post("/api/v1/material-templates/extract", headers=headers,
                           files={"file": ("requirements.pdf", b"bytes")})
    assert response.status_code == 200, response.text
    assert response.json()["items"] == [
        {"name": "护照", "required": True, "format_hint": "PDF"},
    ]


def test_extract_endpoint_errors_clearly(client, db, monkeypatch):
    employee = make_member(db, role="employee")
    headers = login(client, employee)
    monkeypatch.delenv("DIFY_BASE_URL", raising=False)
    monkeypatch.delenv("DIFY_APP_KEY_MATERIAL_TEMPLATE", raising=False)
    get_settings.cache_clear()
    response = client.post("/api/v1/material-templates/extract", headers=headers,
                           files={"file": ("requirements.pdf", b"bytes")})
    assert response.status_code == 503
    assert response.json()["code"] == "EXTRACTION_UNAVAILABLE"
    get_settings.cache_clear()

    unsupported = client.post("/api/v1/material-templates/extract", headers=headers,
                              files={"file": ("payload.exe", b"bytes")})
    assert unsupported.status_code == 415
