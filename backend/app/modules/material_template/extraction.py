"""材料清单 AI 抽取。

照 profile/extraction.py 的写法：文件上传给 Dify → 阻塞执行工作流 →
读取 outputs['extracted'] → 校验。抽取结果只返回预览，不落库。
"""

import json
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.core.errors import AppError

MAX_ITEMS = 50
NAME_LIMIT = 255
DESCRIPTION_LIMIT = 500
FORMAT_HINT_LIMIT = 200
ERROR_MESSAGE = "材料清单抽取暂不可用或返回结果无效，可改用手工建模板"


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


def items(value) -> list[dict]:
    """把模型输出校验成条目列表；缺 name 的条目丢弃，超长截断。"""
    data = json_value(value) if isinstance(value, str) else value
    if not isinstance(data, list):
        raise _unavailable()
    if len(data) > MAX_ITEMS:
        raise _unavailable("抽取结果超过 50 条，请拆分文档或改用手工建模板")
    result = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str):
            continue
        name = name.strip()
        if not name:
            continue
        result.append({
            "name": name[:NAME_LIMIT],
            "description": _text(item.get("description"), DESCRIPTION_LIMIT),
            "required": item.get("required") is True,
            "format_hint": _text(item.get("format_hint"), FORMAT_HINT_LIMIT),
        })
    if not result:
        raise _unavailable()
    return result


def workflow(user_id: int, document: Path) -> list[dict]:
    settings = get_settings()
    error = _unavailable()
    if not settings.dify_base_url or not settings.dify_app_key_material_template:
        raise error
    url = settings.dify_base_url.rstrip("/")
    if not url.endswith("/v1"):
        url += "/v1"
    try:
        with httpx.Client(
            base_url=url + "/",
            timeout=120,
            headers={"Authorization": "Bearer " + settings.dify_app_key_material_template},
        ) as client:
            actor = str(user_id)
            # 工作流只声明一个文件变量，后端按 parameters 返回的变量名填写。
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
