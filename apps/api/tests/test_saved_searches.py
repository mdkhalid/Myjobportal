import pytest

from app.core.errors import ApiError
from app.modules.saved_searches.service import validate_filters


def test_validate_filters_cleans_values() -> None:
    cleaned = validate_filters(
        {
            "q": "  python  ",
            "region": "both",
            "country": "in",
            "remote_type": "remote",
            "employment_type": "full_time",
            "seniority": "senior",
            "salary_min": 50000,
            "posted_within_days": 7,
        }
    )
    assert cleaned["q"] == "python"
    assert cleaned["country"] == "IN"
    assert cleaned["remote_type"] == "remote"
    assert cleaned["salary_min"] == 50000


def test_validate_filters_drops_empty_values() -> None:
    assert validate_filters({"q": "", "region": None, "country": ""}) == {}


def test_validate_filters_rejects_unknown_and_invalid() -> None:
    with pytest.raises(ApiError) as exc:
        validate_filters({"bogus": 1})
    assert exc.value.status_code == 422

    with pytest.raises(ApiError):
        validate_filters({"remote_type": "teleport"})

    with pytest.raises(ApiError):
        validate_filters({"region": "mars"})

    with pytest.raises(ApiError):
        validate_filters({"salary_min": -5})

    with pytest.raises(ApiError):
        validate_filters({"posted_within_days": True})
