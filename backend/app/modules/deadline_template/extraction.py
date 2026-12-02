"""学业节点模板 AI 抽取。"""

import json
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.core.errors import AppError

MAX_ITEMS = 50
TITLE_LIMIT = 255
DESCRIPTION_LIMIT = 1000
MAX_OFFSET_DAYS = 3650
ERROR_MESSAGE = "节点模板抽取暂不可用或返回结果无效，可改用手工建模板"
DEADLINE_TYPES = {"paper", "exam", "application", "visa", "other"}


def _unavailable(message: str = ERROR_MESSAGE) -> AppError:
    return AppError("EXTRACTION_UNAVAILABLE", 503, message)


def json_value(value):
    if not isinstance(value, str):
        return value
    text = value.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return json.loads(text.strip())


def _text(value, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip()[:limit] or None


def _offset(value) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(-MAX_OFFSET_DAYS, min(MAX_OFFSET_DAYS, number))


def _reminder_days(value) -> list[int]:
    if not isinstance(value, list):
        return [7, 3, 1]
    days: set[int] = set()
    for item in value:
        try:
            day = int(item)
        except (TypeError, ValueError):
            continue
        if 1 <= day <= 365:
            days.add(day)
    return sorted(days, reverse=True) or [7, 3, 1]


def items(value) -> list[dict]:
    data = json_value(value) if isinstance(value, str) else value
    if not isinstance(data, list):
        raise _unavailable()
    if len(data) > MAX_ITEMS:
        raise _unavailable("抽取结果超过 50 条，请拆分文档或改用手工建模板")
    result = []
    for item in data:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        deadline_type = item.get("deadline_type")
        if deadline_type not in DEADLINE_TYPES:
            deadline_type = "other"
        result.append({
            "title": title.strip()[:TITLE_LIMIT],
            "deadline_type": deadline_type,
            "description": _text(item.get("description"), DESCRIPTION_LIMIT),
            "offset_days": _offset(item.get("offset_days")),
            "reminder_enabled": item.get("reminder_enabled") is not False,
            "reminder_days": _reminder_days(item.get("reminder_days")),
        })
    if not result:
        raise _unavailable()
    return result


def workflow(user_id: int, document: Path) -> list[dict]:
    settings = get_settings()
    error = _unavailable()
    if not settings.dify_base_url or not settings.dify_app_key_deadline_template:
        raise error
    url = settings.dify_base_url.rstrip("/")
    if not url.endswith("/v1"):
        url += "/v1"
    try:
        with httpx.Client(
            base_url=url + "/",
            timeout=120,
            headers={"Authorization": "Bearer " + settings.dify_app_key_deadline_template},
        ) as client:
            actor = str(user_id)
            params = client.get("parameters", params={"user": actor}).raise_for_status().json()
            names = [f["file"]["variable"] for f in params["user_input_form"] if "file" in f]
            if len(names) != 1:
                raise error
            with document.open("rb") as stream:
                upload = client.post(
                    "files/upload",
                    data={"user": actor},
                    files={"file": (document.name, stream)},
                )
            file_id = upload.raise_for_status().json()["id"]
            inputs = {
                names[0]: {
                    "type": "document",
                    "transfer_method": "local_file",
                    "upload_file_id": file_id,
                }
            }
            response = client.post(
                "workflows/run",
                json={"user": actor, "response_mode": "blocking", "inputs": inputs},
            )
            data = response.raise_for_status().json()["data"]
            if data["status"] != "succeeded":
                raise error
            return items(data["outputs"]["extracted"])
    except AppError:
        raise
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        raise error from exc
