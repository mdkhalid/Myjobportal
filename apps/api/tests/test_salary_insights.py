import pytest

from app.modules.career.salary import midpoint, percentile, summarize_salaries


def test_midpoint_variants() -> None:
    assert midpoint(100, 200) == 150.0
    assert midpoint(100, None) == 100.0
    assert midpoint(None, 200) == 200.0
    assert midpoint(None, None) is None


def test_percentile_nearest_rank() -> None:
    values = [10.0, 20.0, 30.0, 40.0]
    assert percentile(values, 0) == 10.0
    assert percentile(values, 25) == 10.0
    assert percentile(values, 50) == 20.0
    assert percentile(values, 100) == 40.0
    assert percentile([], 50) is None


def test_summarize_with_sources_and_small_sample_warning() -> None:
    rows = [
        {"salary_min": 100, "salary_max": 120, "source": "remoteok"},
        {"salary_min": 200, "salary_max": None, "source": "remotive"},
        {"salary_min": None, "salary_max": None, "source": "remoteok"},
    ]
    out = summarize_salaries(rows, currency="usd", window_days=90)

    assert out.currency == "USD"
    assert out.sample_size == 2
    assert out.sources == ["remoteok", "remotive"]
    assert out.band.min == 110.0
    assert out.band.max == 200.0
    assert out.band.median == 110.0
    assert any("Small sample" in warning for warning in out.warnings)


def test_summarize_empty_is_honest() -> None:
    out = summarize_salaries([], currency="EUR", window_days=30)
    assert out.sample_size == 0
    assert out.band.min is None
    assert out.percentiles.p50 is None
    assert out.warnings  # small-sample warning still present


def test_summarize_large_sample_no_warning() -> None:
    rows = [
        {"salary_min": 100 + i, "salary_max": 120 + i, "source": "s"}
        for i in range(12)
    ]
    out = summarize_salaries(rows, currency="USD", window_days=180)
    assert out.sample_size == 12
    assert out.warnings == []
    assert out.percentiles.p50 == pytest.approx(115.0, abs=1.0)
