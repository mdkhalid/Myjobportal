"""Preference learning from feedback (F-MEM-03, part of F-MEM-04).

Save/dismiss/apply signals on matches are recorded as append-only
``preference_signals`` (with a snapshot of the job features at signal time)
and aggregated deterministically into per-user adjustments in ``[-1, 1]``
per dimension (company, skill, remote_type, seniority, employment_type,
region). Matching converts those adjustments into a bounded score
adjustment (see ``learned_adjustment``) and cites them in the rationale.

Guarantees:
- Per-user only: signals and weights are scoped by ``user_id``; there is no
  cross-user learning. Global improvements from de-identified aggregates are
  not implemented (no admin aggregate endpoint ships with this slice).
- Learning can be disabled (profile toggle and/or a denied
  ``memory_learning`` consent). While disabled, signals are not recorded and
  stored weights are not applied; manual facts/answers keep working.
- Forgetting clears the user's signals and learned weights.

Aggregation (pure, in ``compute_preference_weights``): for each dimension
key, ``adjustment = sum(weights) / (sum(|weights|) + 1)`` clipped to
``[-1, 1]`` (the numerator never exceeds the strength term, so the bound
holds by construction). One applied signal yields ``0.5``; repeated
same-direction signals saturate towards ``1``; opposing signals cancel.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, cast
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import (
    Consent,
    ConsentScope,
    Job,
    LearnedPreferenceProfile,
    MemoryEvent,
    PreferenceSignal,
    User,
)

SIGNAL_WEIGHTS: dict[str, float] = {
    "applied": 1.0,
    "saved": 0.6,
    "dismissed": -1.0,
    "viewed": 0.1,
    "unsaved": -0.6,
}

DIMENSIONS = ("company", "skill", "remote_type", "seniority", "employment_type", "region")
SCALAR_DIMENSIONS = ("remote_type", "seniority", "employment_type", "region")
LEARNING_CONSENT_VERSION = "preference-learning-v1"
MIN_ADJUSTMENT = 0.05

# Score-point budget per dimension (before the global cap).
_DIMENSION_POINTS = {
    "company": 10.0,
    "remote_type": 3.0,
    "seniority": 3.0,
    "employment_type": 2.0,
    "region": 2.0,
}
_SKILL_POINTS = 6.0
ADJUSTMENT_CAP = 15.0
_REASON_THRESHOLD = 0.25


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _enum_str(value: object) -> str | None:
    if value is None:
        return None
    text = value.value if hasattr(value, "value") else str(value)
    return text or None


def normalize_company(name: str | None) -> str | None:
    """Canonical company key for learned weights. Pure."""
    if not name:
        return None
    cleaned = " ".join(re.findall(r"[a-z0-9]+", name.lower()))
    return cleaned or None


def job_features(job: Job, company_name: str | None = None) -> dict[str, Any]:
    """Snapshot the learnable features of a job at signal time. Pure-ish."""
    from app.modules.matching.scoring import normalize_skill

    skills = sorted({normalize_skill(str(s)) for s in (job.skills or []) if str(s).strip()})
    return {
        "company": normalize_company(company_name),
        "skills": skills,
        "remote_type": _enum_str(job.remote_type),
        "seniority": _enum_str(job.seniority),
        "employment_type": _enum_str(job.employment_type),
        "region": job.region,
    }


def compute_preference_weights(signals: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Aggregate signal dicts ({action|weight, features}) into adjustments. Pure."""
    totals: dict[str, dict[str, list[float]]] = {dim: {} for dim in DIMENSIONS}
    for signal in signals:
        weight = signal.get("weight")
        if not isinstance(weight, (int, float)) or isinstance(weight, bool):
            weight = SIGNAL_WEIGHTS.get(str(signal.get("action") or ""), 0.0)
        if not weight:
            continue
        features = signal.get("features") or {}
        contributions: list[tuple[str, str]] = []
        company = features.get("company")
        if isinstance(company, str) and company:
            contributions.append(("company", company))
        for skill in features.get("skills") or []:
            if isinstance(skill, str) and skill:
                contributions.append(("skill", skill))
        for dim in SCALAR_DIMENSIONS:
            value = features.get(dim)
            if isinstance(value, str) and value:
                contributions.append((dim, value))
        for dim, key in contributions:
            bucket = totals[dim].setdefault(key, [0.0, 0.0])
            bucket[0] += float(weight)
            bucket[1] += abs(float(weight))

    weights: dict[str, dict[str, float]] = {}
    for dim, entries in totals.items():
        adjusted: dict[str, float] = {}
        for key, (total, strength) in entries.items():
            value = round(total / (strength + 1.0), 4)
            if abs(value) >= MIN_ADJUSTMENT:
                adjusted[key] = value
        weights[dim] = adjusted
    return weights


def learned_adjustment(
    weights: dict[str, Any] | None,
    *,
    company_name: str | None = None,
    skills: Any = (),
    remote_type: Any = None,
    seniority: Any = None,
    employment_type: Any = None,
    region: str | None = None,
) -> tuple[float, list[str]]:
    """Convert learned weights into bounded score points + human reasons. Pure."""
    if not weights:
        return 0.0, []
    points = 0.0
    reasons: list[str] = []

    def _add(label: str, key: str | None, adjustment: float, budget: float) -> None:
        nonlocal points
        points += adjustment * budget
        direction = "positive" if adjustment > 0 else "negative"
        reasons.append(
            f"Learned preference: mostly {direction} signals for {label} '{key}' "
            f"({adjustment:+.2f})"
        )

    company_key = normalize_company(company_name)
    company_adj = (weights.get("company") or {}).get(company_key) if company_key else None
    if isinstance(company_adj, (int, float)) and company_adj:
        _add("company", company_key, float(company_adj), _DIMENSION_POINTS["company"])

    skill_weights = weights.get("skill") or {}
    skill_adjs = [
        float(skill_weights[skill])
        for skill in skills
        if isinstance(skill_weights.get(skill), (int, float))
    ]
    if skill_adjs:
        mean_adj = sum(skill_adjs) / len(skill_adjs)
        if abs(mean_adj) >= _REASON_THRESHOLD:
            points += mean_adj * _SKILL_POINTS
            direction = "positive" if mean_adj > 0 else "negative"
            reasons.append(
                f"Learned preference: mostly {direction} signals for this job's skills "
                f"({mean_adj:+.2f})"
            )
        else:
            points += mean_adj * _SKILL_POINTS

    scalar_values = {
        "remote_type": _enum_str(remote_type),
        "seniority": _enum_str(seniority),
        "employment_type": _enum_str(employment_type),
        "region": region,
    }
    for dim, value in scalar_values.items():
        if not value:
            continue
        adj = (weights.get(dim) or {}).get(value)
        if isinstance(adj, (int, float)) and adj and abs(float(adj)) >= _REASON_THRESHOLD:
            _add(dim, value, float(adj), _DIMENSION_POINTS[dim])
        elif isinstance(adj, (int, float)) and adj:
            points += float(adj) * _DIMENSION_POINTS[dim]

    return round(max(-ADJUSTMENT_CAP, min(ADJUSTMENT_CAP, points)), 2), reasons


def _record_event(
    db: AsyncSession,
    user_id: str,
    event_type: str,
    entity_id: str | None,
    payload: dict[str, Any],
) -> None:
    db.add(
        MemoryEvent(
            user_id=user_id,
            type=event_type,
            entity="preference",
            entity_id=entity_id,
            payload=payload,
        )
    )


async def _latest_learning_consent(db: AsyncSession, user_id: str) -> bool | None:
    """Latest ``memory_learning`` consent: True/False, or None if never recorded."""
    row = await db.scalar(
        select(Consent)
        .where(Consent.user_id == user_id, Consent.scope == ConsentScope.memory_learning)
        .order_by(Consent.created_at.desc(), Consent.id.desc())
        .limit(1)
    )
    return None if row is None else bool(row.granted)


async def is_learning_enabled(db: AsyncSession, user_id: str) -> bool:
    """Default on; off when the profile toggle is off or consent was denied."""
    profile = await db.get(LearnedPreferenceProfile, str(user_id))
    if profile is not None and not profile.enabled:
        return False
    return await _latest_learning_consent(db, str(user_id)) is not False


async def get_learned_weights(db: AsyncSession, user_id: str) -> dict[str, Any]:
    """Weights to apply in scoring; ``{}`` when learning is disabled/absent."""
    if not await is_learning_enabled(db, str(user_id)):
        return {}
    profile = await db.get(LearnedPreferenceProfile, str(user_id))
    if profile is None:
        return {}
    return dict(profile.weights or {})


async def _ensure_profile(db: AsyncSession, user_id: str) -> LearnedPreferenceProfile:
    profile = await db.get(LearnedPreferenceProfile, str(user_id))
    if profile is None:
        profile = LearnedPreferenceProfile(user_id=str(user_id), enabled=True, weights={})
        db.add(profile)
        await db.flush()
    return profile


def _signal_dict(signal: PreferenceSignal) -> dict[str, Any]:
    return {
        "id": str(signal.id),
        "job_id": str(signal.job_id) if signal.job_id else None,
        "action": signal.action,
        "weight": float(signal.weight),
        "features": dict(signal.features or {}),
        "created_at": signal.created_at.isoformat() if signal.created_at else None,
    }


async def _preferences_dict(
    db: AsyncSession, user: User, *, signals_limit: int = 20
) -> dict[str, Any]:
    profile = await db.get(LearnedPreferenceProfile, str(user.id))
    rows = list(
        (
            await db.scalars(
                select(PreferenceSignal)
                .where(PreferenceSignal.user_id == user.id)
                .order_by(PreferenceSignal.created_at.desc(), PreferenceSignal.id.desc())
                .limit(max(0, signals_limit))
            )
        ).all()
    )
    return {
        "enabled": await is_learning_enabled(db, str(user.id)),
        "weights": dict(profile.weights or {}) if profile else {},
        "signal_count": int(profile.signal_count or 0) if profile else len(rows),
        "signals": [_signal_dict(row) for row in rows],
        "updated_at": profile.updated_at.isoformat() if profile and profile.updated_at else None,
    }


async def get_preferences(
    db: AsyncSession, user: User, *, signals_limit: int = 20
) -> dict[str, Any]:
    return await _preferences_dict(db, user, signals_limit=signals_limit)


async def record_preference_signal(
    db: AsyncSession,
    user: User,
    job: Job,
    action: str,
    *,
    company_name: str | None = None,
) -> PreferenceSignal | None:
    """Record one feedback signal and re-aggregate weights. Flushes, never commits.

    Returns ``None`` (no row written) when learning is disabled for the user.
    """
    if action not in SIGNAL_WEIGHTS:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid preference action: {action}")
    if not await is_learning_enabled(db, str(user.id)):
        return None

    signal = PreferenceSignal(
        id=str(uuid4()),
        user_id=str(user.id),
        job_id=str(job.id) if job.id else None,
        action=action,
        weight=SIGNAL_WEIGHTS[action],
        features=job_features(job, company_name),
    )
    db.add(signal)
    await db.flush()

    rows = list(
        (
            await db.scalars(
                select(PreferenceSignal)
                .where(PreferenceSignal.user_id == user.id)
                .order_by(PreferenceSignal.created_at.asc(), PreferenceSignal.id.asc())
            )
        ).all()
    )
    profile = await _ensure_profile(db, str(user.id))
    profile.weights = cast(
        dict[str, object],
        compute_preference_weights(
            [
                {"action": row.action, "weight": row.weight, "features": dict(row.features or {})}
                for row in rows
            ]
        ),
    )
    profile.signal_count = len(rows)
    _record_event(
        db,
        str(user.id),
        "preference.signal_recorded",
        str(signal.id),
        {"action": action, "job_id": signal.job_id, "signal_count": len(rows)},
    )
    await db.flush()

    # Consented de-identified global aggregates (best-effort refresh).
    from app.modules.memory.global_preferences import record_global_signal

    await record_global_signal(
        db,
        user_id=str(user.id),
        weight=float(signal.weight),
        features=signal.features,
    )
    return signal


async def set_learning_enabled(
    db: AsyncSession, user: User, enabled: bool, *, signals_limit: int = 20
) -> dict[str, Any]:
    """Toggle learning; also records the matching ``memory_learning`` consent."""
    profile = await _ensure_profile(db, str(user.id))
    profile.enabled = enabled
    db.add(
        Consent(
            id=str(uuid4()),
            user_id=str(user.id),
            scope=ConsentScope.memory_learning,
            granted=enabled,
            version=LEARNING_CONSENT_VERSION,
        )
    )
    _record_event(
        db, str(user.id), "preference.toggled", None, {"enabled": enabled}
    )
    await db.commit()
    await db.refresh(profile)
    return await _preferences_dict(db, user, signals_limit=signals_limit)


async def forget_preferences(db: AsyncSession, user: User) -> None:
    """Forget all learned preference data (signals + weights). Keeps the toggle."""
    prior_count = int(
        await db.scalar(
            select(func.count(PreferenceSignal.id)).where(PreferenceSignal.user_id == user.id)
        )
        or 0
    )
    await db.execute(delete(PreferenceSignal).where(PreferenceSignal.user_id == user.id))
    profile = await db.get(LearnedPreferenceProfile, str(user.id))
    if profile is not None:
        profile.weights = {}
        profile.signal_count = 0
    _record_event(
        db, str(user.id), "preference.forgotten", None, {"signals_removed": prior_count}
    )
    await db.commit()
