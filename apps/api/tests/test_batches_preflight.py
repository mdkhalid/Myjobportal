from app.modules.batches.preflight import quota_shortfalls, run_preflight
from app.modules.usage.schemas import QuotaMetric


def _candidate(job_id: str, **overrides: object) -> dict:
    candidate: dict = {
        "job_id": job_id,
        "job_exists": True,
        "job_status": "active",
        "match_status": "new",
        "has_application": False,
    }
    candidate.update(overrides)
    return candidate


def test_preflight_reports_exclusions_and_dedupes() -> None:
    result = run_preflight(
        [
            _candidate("j1"),
            _candidate("j1"),
            _candidate("j2", job_status="expired"),
            _candidate("j3", has_application=True),
            _candidate("j4", match_status="applied"),
            _candidate("j5", match_status="dismissed"),
            _candidate("j6", job_exists=False),
            _candidate("j7"),
        ]
    )

    assert result["accepted"] == ["j1", "j7"]
    reasons = {item["job_id"]: item["reason"] for item in result["exclusions"]}
    assert reasons == {
        "j1": "duplicate",
        "j2": "job_expired",
        "j3": "already_applied",
        "j4": "already_applied",
        "j5": "dismissed",
        "j6": "job_not_found",
    }
    assert result["total_requested"] == 8


def test_preflight_caps_at_default_and_hard_limits() -> None:
    candidates = [_candidate(f"j{i}") for i in range(60)]

    default = run_preflight(candidates)
    assert len(default["accepted"]) == 25
    assert [e["reason"] for e in default["exclusions"]] == ["over_limit"] * 35

    hard = run_preflight(candidates, limit=500)
    assert len(hard["accepted"]) == 50

    small = run_preflight(candidates, limit=2)
    assert small["accepted"] == ["j0", "j1"]


def _metric(limit: int | None, used: int) -> QuotaMetric:
    remaining = None if limit is None else max(0, limit - used)
    return QuotaMetric(limit=limit, used=used, remaining=remaining, period="monthly")


def test_quota_shortfalls_reports_missing_capacity() -> None:
    quotas = {
        "monthly_generation_limit": _metric(5, 2),
        "monthly_application_limit": _metric(None, 0),
        "daily_batch_limit": _metric(1, 1),
    }
    assert quota_shortfalls(quotas, accepted=3) == {"daily_batch_limit": 1}
    assert quota_shortfalls(quotas, accepted=4) == {
        "monthly_generation_limit": 1,
        "daily_batch_limit": 1,
    }
    assert quota_shortfalls(quotas, accepted=0) == {"daily_batch_limit": 1}
