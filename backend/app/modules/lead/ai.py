"""签约合同审核与学籍起草的 Dify 工作流客户端。

合同审核通过后由业务层推进签约，学籍建议由员工确认后提交。
工作流不可用或输出无法解析时抛出 AiUnavailable / AiInvalid，由业务层转人工处理。
"""

import json
import re
from datetime import date

import httpx

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.profile.extraction import json_value, word_text


class AiUnavailable(Exception):
    state = "unavailable"


class AiInvalid(Exception):
    state = "uncertain"


def _url(base: str) -> str:
    url = base.rstrip("/")
    return url if url.endswith("/v1") else url + "/v1"


def _run(app_key: str, inputs: dict, *, user_id: int, timeout: float = 60) -> dict:
    settings = get_settings()
    if not settings.dify_base_url or not app_key:
        raise AiUnavailable()
    try:
        with httpx.Client(base_url=_url(settings.dify_base_url) + "/", timeout=timeout,
                          headers={"Authorization": "Bearer " + app_key}) as client:
            response = client.post("workflows/run", json={
                "user": str(user_id),
                "response_mode": "blocking",
                "inputs": inputs,
            })
            data = response.raise_for_status().json()["data"]
            if data["status"] != "succeeded":
                raise AiUnavailable()
            if not isinstance(data["outputs"], dict):
                raise AiInvalid()
            return data["outputs"]
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise AiUnavailable() from exc


def _object_output(value) -> dict:
    try:
        result = json_value(value)
    except ValueError as exc:
        raise AiInvalid() from exc
    if not isinstance(result, dict):
        raise AiInvalid()
    return result


def review_contract(path, user_id: int) -> dict:
    """返回 {state, pass, issues, key_facts, raw}；失败/存疑一律不通过。"""
    settings = get_settings()
    if not settings.dify_base_url or not settings.dify_app_key_contract:
        raise AiUnavailable()
    inputs: dict = {}
    if path.suffix == ".pdf":
        helper = httpx.Client(base_url=_url(settings.dify_base_url) + "/", timeout=60,
                              headers={"Authorization": "Bearer " + settings.dify_app_key_contract})
        try:
            with helper as client:
                params = client.get("parameters", params={"user": str(user_id)}).raise_for_status().json()
                names = [f["file"]["variable"] for f in params["user_input_form"] if "file" in f]
                if len(names) != 1:
                    raise AiUnavailable()
                with path.open("rb") as stream:
                    upload = client.post("files/upload", data={"user": str(user_id)},
                                         files={"file": (path.name, stream)})
                file_id = upload.raise_for_status().json()["id"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise AiUnavailable() from exc
        inputs[names[0]] = {"type": "document", "transfer_method": "local_file",
                            "upload_file_id": file_id}
    elif path.suffix == ".docx":
        try:
            inputs["text"] = word_text(path)
        except AppError as exc:
            raise AiInvalid() from exc
    else:
        raise AiUnavailable()

    outputs = _run(settings.dify_app_key_contract, inputs, user_id=user_id)
    review = _object_output(outputs.get("review"))
    raw = outputs.get("raw")
    passed = review.get("pass")
    issues = review.get("issues")
    facts = review.get("key_facts")
    if not isinstance(passed, bool) or not isinstance(issues, list) or not isinstance(facts, (dict, type(None))):
        raise AiInvalid()
    clean = []
    for item in issues:
        text = " ".join(str(item).split()).strip()
        if text and text not in clean:
            clean.append(text[:300])
        if len(clean) >= 10:
            break
    return {
        "state": "passed" if passed else "failed",
        "pass": passed,
        "issues": clean,
        "key_facts": facts or {},
        "raw": raw if isinstance(raw, str) else json.dumps(review, ensure_ascii=False),
    }


def _text(value, limit: int) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split()).strip()
    return text[:limit] or None


def _enroll_date(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def draft_student(user_id: int, lead: dict, follow_ups: list, teachers: list) -> dict:
    settings = get_settings()
    outputs = _run(settings.dify_app_key_draft, {
        "lead_json": json.dumps(lead, ensure_ascii=False, default=str),
        "follow_ups_json": json.dumps(follow_ups, ensure_ascii=False, default=str),
        "teachers_json": json.dumps(teachers, ensure_ascii=False),
    }, user_id=user_id)
    draft = _object_output(outputs.get("draft"))
    teacher_ids = {int(item["id"]) for item in teachers if item.get("id") is not None}
    teacher_id = draft.get("class_teacher_id")
    try:
        teacher_id = int(teacher_id) if teacher_id is not None else None
    except (TypeError, ValueError):
        teacher_id = None
    if teacher_id not in teacher_ids:
        teacher_id = None
    username = _text(draft.get("username"), 32)
    if username and not re.match(r"^[a-zA-Z0-9_.-]{3,32}$", username):
        username = None
    basis = draft.get("basis")
    basis = {str(k): _text(v, 200) or "" for k, v in (basis or {}).items()} if isinstance(basis, dict) else {}
    return {
        "school": _text(draft.get("school"), 128),
        "major": _text(draft.get("major"), 128),
        "grade": _text(draft.get("grade"), 32),
        "enroll_date": _enroll_date(draft.get("enroll_date")),
        "abroad_country": _text(draft.get("abroad_country"), 64),
        "class_teacher_id": teacher_id,
        "username": username,
        "basis": {k: v for k, v in basis.items() if v},
    }
