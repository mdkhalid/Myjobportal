from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.modules.portals.schemas import AdapterMetricsOut
from app.modules.portals.service import _metrics_from_attempts


def _attempt(stage: str, *, dry_run: bool = False, latency_ms: int = 0):
    created = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return SimpleNamespace(
        stage=stage,
        evidence={"dry_run": dry_run},
        created_at=created,
        updated_at=created + timedelta(milliseconds=latency_ms),
    )


def test_metrics_aggregate_real_attempts_only():
    attempts = [
        _attempt("submitted", latency_ms=1000),
        _attempt("submitted", latency_ms=2000),
        _attempt("submitted", dry_run=True, latency_ms=9000),
        _attempt("failed", latency_ms=500),
        _attempt("awaiting_user"),
        _attempt("awaiting_user"),
    ]

    metrics = _metrics_from_attempts(attempts, 30)

    assert metrics.window_days == 30
    assert metrics.attempts == 5
    assert metrics.submitted == 2
    assert metrics.failed == 1
    assert metrics.handoffs == 2
    assert metrics.success_rate == 0.6667
    assert metrics.handoff_rate == 0.4
    assert metrics.avg_latency_ms == 1166.7


def test_metrics_without_attempts_are_zeroed():
    assert _metrics_from_attempts([], 7) == AdapterMetricsOut(window_days=7)


def test_metrics_accept_string_stages_and_missing_timestamps():
    attempts = [
        SimpleNamespace(stage="submitted", evidence=None, created_at=None, updated_at=None),
        SimpleNamespace(stage="failed", evidence={}, created_at=None, updated_at=None),
    ]

    metrics = _metrics_from_attempts(attempts, 14)

    assert metrics.attempts == 2
    assert metrics.submitted == 1
    assert metrics.failed == 1
    assert metrics.success_rate == 0.5
    assert metrics.avg_latency_ms is None
