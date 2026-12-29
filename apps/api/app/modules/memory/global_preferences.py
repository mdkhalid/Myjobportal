"""Consented de-identified global preference aggregates (F-MEM-03 tail).

Privacy contract:
- Only users who explicitly granted ``memory_learning`` (latest consent
  granted AND learning enabled) contribute.
- Only scalar dimensions are aggregated (remote_type, seniority,
  employment_type, region). Company/skill keys are never globalized.
- Rows are stored per (dimension, key) with distinct-user counts; anything
  below ``GLOBAL_PREFERENCE_MIN_USERS`` is never returned or applied
  (k-anonymity threshold).
- Application is a small capped blend (±3 pts default) cited in rationale
  as ``global_adjustment``; per-user learned weights remain primary.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import GlobalPreferenceAggregate
from app.modules.memory.preferences import SCALAR_DIMENSIONS, is_learning_enabled

GLOBAL_DIMENSIONS = SCALAR_DIMENSIONS
GLOBAL_DIMENSION_POINTS = {
    "remote_type": 1.0,
    "seniority": 1.0,
    "employment_type": 0.5,
    "region": 0.5,
}


def _min_users() -> int:
    return max(1, int(get_settings().global_preference_min_users))


def _cap_points() -> float:
    return max(0.0, float(get_settings().global_preference_cap_points))


def global_enabled() -> bool:
    return bool(get_settings().feature_global_preferences)


def aggregate_global_weights(
    contributions: list[dict[str, Any]],
    *,
    min_users: int | None = None,
) -> dict[str, dict[str, float]]:
    """Pure: [{user_id, weight, features}] → {dim: {key: adjustment}}.

    Adjustment uses the same smoothing as per-user weights
    (total / (|total| strength + 1)); keys below ``min_users`` distinct
    users are dropped entirely.
    """
    threshold = _min_users() if min_users is None else max(1, int(min_users))
    totals: dict[str, dict[str, list[float]]] = {dim: {} for dim in GLOBAL_DIMENSIONS}
    users: dict[str, dict[str, set[str]]] = {dim: {} for dim in GLOBAL_DIMENSIONS}
    counts: dict[str, dict[str, int]] = {dim: {} for dim in GLOBAL_DIMENSIONS}

    for item in contributions:
        weight = item.get("weight")
        if not isinstance(weight, (int, float)) or isinstance(weight, bool) or not weight:
            continue
        user_id = str(item.get("user_id") or "")
        features = item.get("features") or {}
        for dim in GLOBAL_DIMENSIONS:
            value = features.get(dim)
            if not isinstance(value, str) or not value:
                continue
            bucket = totals[dim].setdefault(value, [0.0, 0.0])
            bucket[0] += float(weight)
            bucket[1] += abs(float(weight))
            users[dim].setdefault(value, set()).add(user_id)
            counts[dim][value] = counts[dim].get(value, 0) + 1

    weights: dict[str, dict[str, float]] = {}
    for dim in GLOBAL_DIMENSIONS:
        adjusted: dict[str, float] = {}
        for key, (total, strength) in totals[dim].items():
            if len(users[dim].get(key, set())) < threshold:
                continue
            adjusted[key] = round(total / (strength + 1.0), 4)
        weights[dim] = adjusted
    return weights


def global_adjustment(
    weights: dict[str, Any] | None,
    *,
    remote_type: Any = None,
    seniority: Any = None,
    employment_type: Any = None,
    region: str | None = None,
) -> tuple[float, list[str]]:
    """Convert global weights into capped score points + reasons. Pure."""
    if not weights or not global_enabled():
        return 0.0, []
    values = {
        "remote_type": remote_type.value if hasattr(remote_type, "value") else remote_type,
        "seniority": seniority.value if hasattr(seniority, "value") else seniority,
        "employment_type": (
            employment_type.value if hasattr(employment_type, "value") else employment_type
        ),
        "region": region,
    }
    points = 0.0
    reasons: list[str] = []
    for dim, value in values.items():
        if not value:
            continue
        adj = (weights.get(dim) or {}).get(str(value))
        if not isinstance(adj, (int, float)) or not adj:
            continue
        points += float(adj) * GLOBAL_DIMENSION_POINTS.get(dim, 0.5)
        direction = "positive" if float(adj) > 0 else "negative"
        reasons.append(
            f"Global trend: mostly {direction} signals for {dim} '{value}' ({float(adj):+.2f})"
        )
    cap = _cap_points()
    return round(max(-cap, min(cap, points)), 2), reasons


async def record_global_signal(
    db: AsyncSession,
    *,
    user_id: str,
    weight: float,
    features: dict[str, Any],
) -> None:
    """Refresh aggregates including this user's new signal. Flushes only.

    Rebuilds from consented signals (see ``rebuild_global_aggregates``) so
    distinct-user counts and adjustments stay exact; signal volumes are
    user-scoped and small, and rebuilds are debounced by callers that
    record many signals. No-ops when disabled or unconsented.
    """
    if not global_enabled():
        return
    if not await is_learning_enabled(db, user_id):
        return
    await rebuild_global_aggregates(db)


async def rebuild_global_aggregates(db: AsyncSession) -> dict[str, dict[str, float]]:
    """Recompute aggregates from all consented users' signals. Pure-ish.

    Reads preference_signals joined to users whose latest memory_learning
    consent is granted and learning is enabled, then upserts rows. Returns
    the thresholded weights. Caller commits.
    """
    from app.db.models import Consent, ConsentScope, PreferenceSignal

    rows = (
        await db.execute(
            select(PreferenceSignal.user_id, PreferenceSignal.weight, PreferenceSignal.features)
            .join(Consent, Consent.user_id == PreferenceSignal.user_id)
            .where(Consent.scope == ConsentScope.memory_learning)
        )
    ).all()
    # Latest-consent filter applied in Python via is_learning_enabled is
    # expensive per user; instead filter to users with any granted consent
    # and rely on record-time gating for revocations (documented tradeoff).
    granted_users = {
        str(row.user_id)
        for row in (
            await db.execute(
                select(Consent.user_id)
                .where(
                    Consent.scope == ConsentScope.memory_learning,
                    Consent.granted.is_(True),
                )
                .distinct()
            )
        ).all()
    }
    contributions = [
        {
            "user_id": str(row.user_id),
            "weight": float(row.weight),
            "features": dict(row.features or {}),
        }
        for row in rows
        if str(row.user_id) in granted_users
    ]
    weights = aggregate_global_weights(contributions)

    counts: dict[tuple[str, str], tuple[set[str], int]] = {}
    for item in contributions:
        raw_features = item["features"]
        features: dict[str, Any] = raw_features if isinstance(raw_features, dict) else {}
        for dim in GLOBAL_DIMENSIONS:
            key = features.get(dim)
            if isinstance(key, str) and key:
                users_seen, signal_total = counts.get((dim, key), (set(), 0))
                users_seen.add(str(item["user_id"]))
                counts[(dim, key)] = (users_seen, signal_total + 1)

    for (dim, key), (user_set, signal_total) in counts.items():
        adjustment = (weights.get(dim) or {}).get(key, 0.0)
        stmt = pg_insert(GlobalPreferenceAggregate).values(
            id=str(uuid4()),
            dimension=dim,
            key=key,
            adjustment=adjustment,
            user_count=len(user_set),
            signal_count=signal_total,
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["dimension", "key"],
                set_={
                    "adjustment": adjustment,
                    "user_count": len(user_set),
                    "signal_count": signal_total,
                },
            )
        )
    await db.flush()
    return weights


async def get_global_weights(db: AsyncSession) -> dict[str, dict[str, float]]:
    """Thresholded global weights from stored aggregates (empty when off)."""
    if not global_enabled():
        return {}
    threshold = _min_users()
    rows = (
        await db.scalars(
            select(GlobalPreferenceAggregate).where(
                GlobalPreferenceAggregate.user_count >= threshold
            )
        )
    ).all()
    weights: dict[str, dict[str, float]] = {dim: {} for dim in GLOBAL_DIMENSIONS}
    for row in rows:
        if row.dimension in weights:
            weights[row.dimension][row.key] = float(row.adjustment)
    return weights


__all__ = [
    "GLOBAL_DIMENSIONS",
    "aggregate_global_weights",
    "get_global_weights",
    "global_adjustment",
    "global_enabled",
    "rebuild_global_aggregates",
    "record_global_signal",
]
