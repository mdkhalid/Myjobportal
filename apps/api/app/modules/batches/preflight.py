from __future__ import annotations

from typing import Any

from app.modules.usage.schemas import QuotaMetric

DEFAULT_BATCH_LIMIT = 25
HARD_BATCH_CAP = 50

# Deterministic local generation has no LLM/browser cost. The estimate is
# per-item so a real price can be plugged in when paid execution lands.
ESTIMATED_COST_PER_ITEM_USD = 0.0


def exclusion_reason(candidate: dict[str, Any]) -> str | None:
    """Return why a candidate is excluded from a batch, or None to accept."""
    if not candidate.get("job_exists", True):
        return "job_not_found"
    if str(candidate.get("job_status", "active")) != "active":
        return "job_expired"
    if candidate.get("has_application"):
        return "already_applied"
    if str(candidate.get("match_status") or "") == "applied":
        return "already_applied"
    if str(candidate.get("match_status") or "") == "dismissed":
        return "dismissed"
    return None


def run_preflight(candidates: list[dict[str, Any]], *, limit: int | None = None) -> dict[str, Any]:
    """Resolve a selection snapshot into accepted jobs + reported exclusions."""
    cap = min(limit or DEFAULT_BATCH_LIMIT, HARD_BATCH_CAP)
    accepted: list[str] = []
    exclusions: list[dict[str, str]] = []
    seen: set[str] = set()

    for candidate in candidates:
        job_id = str(candidate.get("job_id") or "")
        if not job_id:
            continue
        if job_id in seen:
            exclusions.append({"job_id": job_id, "reason": "duplicate"})
            continue
        seen.add(job_id)
        reason = exclusion_reason(candidate)
        if reason is not None:
            exclusions.append({"job_id": job_id, "reason": reason})
            continue
        if len(accepted) >= cap:
            exclusions.append({"job_id": job_id, "reason": "over_limit"})
            continue
        accepted.append(job_id)

    return {
        "accepted": accepted,
        "exclusions": exclusions,
        "total_requested": len(candidates),
        "estimated_cost_usd": round(len(accepted) * ESTIMATED_COST_PER_ITEM_USD, 4),
    }


def quota_shortfalls(quotas: dict[str, QuotaMetric], *, accepted: int) -> dict[str, int]:
    """Quota required beyond remaining for a batch of ``accepted`` items."""
    requirements = {
        "monthly_generation_limit": accepted,
        "monthly_application_limit": accepted,
        "daily_batch_limit": 1,
    }
    shortfalls: dict[str, int] = {}
    for key, required in requirements.items():
        metric = quotas.get(key)
        if metric is None or metric.limit is None:
            continue
        remaining = (
            metric.remaining
            if metric.remaining is not None
            else max(0, metric.limit - metric.used)
        )
        if required > remaining:
            shortfalls[key] = required - remaining
    return shortfalls


def batch_event(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"type": event_type, "title": event_type, "body": None, "payload": payload}
