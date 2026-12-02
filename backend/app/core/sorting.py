"""列表接口的 sort 参数：`字段` 升序，`-字段` 降序。"""

from app.core.errors import AppError


def parse_sort(raw: str | None, allowed: tuple[str, ...]) -> tuple[str, bool] | None:
    """解析 sort 参数；返回 (字段, 是否降序)，空值表示用默认排序。"""
    if not raw:
        return None
    desc = raw.startswith("-")
    field = raw[1:] if desc else raw
    if field not in allowed:
        raise AppError(
            "INVALID_SORT", 400, "不支持的排序字段",
            {"sort": raw, "allowed": list(allowed)},
        )
    return field, desc
