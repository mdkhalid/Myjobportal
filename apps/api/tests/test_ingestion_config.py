import pytest

from app.core.errors import ApiError
from app.modules.ingestion.config import normalize_source_config


def test_normalize_source_config_accepts_bounded_values() -> None:
    config = normalize_source_config(
        {
            "rate_limit_per_minute": 60,
            "max_items_per_sync": 100,
            "request_timeout_seconds": 30,
            "mapping": {" title ": " position ", "apply_url": "url"},
        }
    )
    assert config == {
        "rate_limit_per_minute": 60,
        "max_items_per_sync": 100,
        "request_timeout_seconds": 30,
        "mapping": {"title": "position", "apply_url": "url"},
    }
    assert normalize_source_config({"rate_limit_per_minute": None}) == {}
    assert normalize_source_config({}) == {}


@pytest.mark.parametrize(
    "config",
    [
        "not-a-dict",
        {"unknown": 1},
        {"rate_limit_per_minute": 0},
        {"rate_limit_per_minute": 601},
        {"rate_limit_per_minute": True},
        {"max_items_per_sync": 501},
        {"request_timeout_seconds": 0},
        {"mapping": "title"},
        {"mapping": {"nope": "field"}},
        {"mapping": {"title": ""}},
        {"mapping": {"title": "x" * 201}},
        {"mapping": {f"title{i}": "v" for i in range(2)}},
    ],
)
def test_normalize_source_config_rejects_invalid(config: object) -> None:
    with pytest.raises(ApiError) as exc_info:
        normalize_source_config(config)
    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "VALIDATION_ERROR"
