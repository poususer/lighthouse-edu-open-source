import pytest

from app.core.errors import AppError
from app.core.sorting import parse_sort


def test_parse_sort_forms():
    assert parse_sort(None, ("create_time",)) is None
    assert parse_sort("", ("create_time",)) is None
    assert parse_sort("create_time", ("create_time",)) == ("create_time", False)
    assert parse_sort("-create_time", ("create_time",)) == ("create_time", True)


def test_parse_sort_rejects_unknown_field():
    with pytest.raises(AppError) as exc:
        parse_sort("-password_hash", ("create_time",))
    assert exc.value.code == "INVALID_SORT"
    assert exc.value.http_status == 400
    assert exc.value.details["allowed"] == ["create_time"]
