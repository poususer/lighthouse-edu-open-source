import json

import httpx
import pytest

from app.core.config import get_settings
from app.modules.lead import ai


def test_pdf_and_review_use_same_dify_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("DIFY_BASE_URL", "http://dify.test")
    monkeypatch.setenv("DIFY_APP_KEY_CONTRACT", "test-key")
    get_settings.cache_clear()
    pdf = tmp_path / "demo.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    calls = []

    def handle(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/parameters"):
            assert request.url.params["user"] == "17"
            result = {"user_input_form": [{"file": {"variable": "document"}}]}
        elif request.url.path.endswith("/upload"):
            assert b'name="user"' in request.content and b"17" in request.content
            result = {"id": "test-file"}
        else:
            payload = json.loads(request.content)
            assert payload["user"] == "17"
            assert payload["inputs"]["document"]["upload_file_id"] == "test-file"
            result = {"data": {"status": "succeeded", "outputs": {"review": "bad json"}}}
        return httpx.Response(200, json=result)

    client = httpx.Client
    monkeypatch.setattr(ai.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw))
    try:
        with pytest.raises(ai.AiInvalid):
            ai.review_contract(pdf, 17)
        assert calls == ["/v1/parameters", "/v1/files/upload", "/v1/workflows/run"]
    finally:
        get_settings.cache_clear()
