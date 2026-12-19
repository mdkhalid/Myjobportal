"""Saved searches and new-match alerts (F-SEARCH-01/02).

A saved search stores the same filters as job search plus a minimum match
score. Evaluating it finds the user's matches at/above that score whose
jobs satisfy the filters; each not-yet-alerted job becomes one deduped
``saved_search_alerts`` row (unique per search+job) and — when alerts are
enabled — one in-app ``saved_search.match`` notification. Dismissed matches
never alert. When alerts are disabled, evaluation only previews candidates
and consumes nothing, so re-enabling later still alerts on the same jobs.

Email digests and quiet hours (F-NOTIF-03/04) are deferred: no mail
provider is wired, so delivery is in-app + SSE only for now.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import (
    EmploymentType,
    Job,
    JobStatus,
    Match,
    MatchStatus,
    RemoteType,
    SavedSearch,
    SavedSearchAlert,
    Seniority,
    User,
)
from app.db.session import set_user_context
from app.modules.feature_flags.service import get_environment_flag
from app.modules.notifications.service import publish_notification
from app.modules.saved_searches.schemas import (
    EvaluateAllOut,
    EvaluateOut,
    SavedSearchOut,
)

FILTER_KEYS = {
    "q",
    "region",
    "country",
    "remote_type",
    "employment_type",
    "seniority",
    "salary_min",
    "posted_within_days",
}
_REGIONS = {"india", "international", "remote_global", "both"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def validate_filters(filters: dict[str, Any]) -> dict[str, Any]:
    """Validate/clean a saved-search filter dict. Pure."""
    unknown = set(filters) - FILTER_KEYS
    if unknown:
        raise ApiError(
            422, "VALIDATION_ERROR", f"Unknown filter(s): {', '.join(sorted(unknown))}"
        )
    cleaned: dict[str, Any] = {}
    for key, value in filters.items():
        if value in (None, ""):
            continue
        if key == "q":
            if not isinstance(value, str):
                raise ApiError(422, "VALIDATION_ERROR", "Filter 'q' must be a string.")
            cleaned[key] = value.strip()
        elif key == "region":
            if str(value) not in _REGIONS:
                raise ApiError(422, "VALIDATION_ERROR", f"Invalid region: {value}")
            cleaned[key] = str(value)
        elif key == "country":
            cleaned[key] = str(value).upper()
        elif key == "remote_type":
            try:
                cleaned[key] = RemoteType(str(value)).value
            except ValueError as exc:
                raise ApiError(422, "VALIDATION_ERROR", f"Invalid remote_type: {value}") from exc
        elif key == "employment_type":
            try:
                cleaned[key] = EmploymentType(str(value)).value
            except ValueError as exc:
                raise ApiError(
                    422, "VALIDATION_ERROR", f"Invalid employment_type: {value}"
                ) from exc
        elif key == "seniority":
            try:
                cleaned[key] = Seniority(str(value)).value
            except ValueError as exc:
                raise ApiError(422, "VALIDATION_ERROR", f"Invalid seniority: {value}") from exc
        elif key in ("salary_min", "posted_within_days"):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ApiError(
                    422, "VALIDATION_ERROR", f"Filter '{key}' must be a non-negative integer."
                )
            cleaned[key] = value
    return {k: v for k, v in cleaned.items() if v not in (None, "")}


def _apply_job_filters(stmt: Any, filters: dict[str, Any]) -> Any:
    conditions: list[Any] = []
    q = filters.get("q")
    if q:
        pattern = f"%{str(q).strip().lower()}%"
        conditions.append(
            func.lower(Job.title).like(pattern) | func.lower(Job.description).like(pattern)
        )
    region = filters.get("region")
    if region and region != "both":
        conditions.append(Job.region == region)
    country = filters.get("country")
    if country:
        conditions.append(Job.country == str(country).upper())
    if filters.get("remote_type"):
        conditions.append(Job.remote_type == RemoteType(str(filters["remote_type"])))
    if filters.get("employment_type"):
        conditions.append(Job.employment_type == EmploymentType(str(filters["employment_type"])))
    if filters.get("seniority"):
        conditions.append(Job.seniority == Seniority(str(filters["seniority"])))
    salary_min = filters.get("salary_min")
    if salary_min is not None:
        conditions.append(Job.salary_max >= int(salary_min))
    posted_within = filters.get("posted_within_days")
    if posted_within is not None:
        cutoff = _now() - timedelta(days=int(posted_within))
        conditions.append(Job.posted_at >= cutoff)
    if conditions:
        stmt = stmt.where(and_(*conditions))
    return stmt


def _out(search: SavedSearch) -> SavedSearchOut:
    return SavedSearchOut(
        id=str(search.id),
        name=search.name,
        filters=dict(search.filters or {}),
        min_score=float(search.min_score),
        alerts_enabled=bool(search.alerts_enabled),
        last_run_at=search.last_run_at.isoformat() if search.last_run_at else None,
        created_at=search.created_at.isoformat() if search.created_at else None,
    )


async def _owned(db: AsyncSession, user: User, search_id: str) -> SavedSearch:
    search = await db.get(SavedSearch, search_id)
    if search is None or str(search.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Saved search not found.")
    return search


async def create_saved_search(
    db: AsyncSession,
    user: User,
    *,
    name: str,
    filters: dict[str, Any],
    min_score: float,
    alerts_enabled: bool,
) -> SavedSearchOut:
    search = SavedSearch(
        id=str(uuid4()),
        user_id=str(user.id),
        name=name,
        filters=validate_filters(filters or {}),
        min_score=float(min_score),
        alerts_enabled=bool(alerts_enabled),
    )
    db.add(search)
    await db.commit()
    await db.refresh(search)
    return _out(search)


async def list_saved_searches(db: AsyncSession, user: User) -> list[SavedSearchOut]:
    rows = await db.scalars(
        select(SavedSearch)
        .where(SavedSearch.user_id == user.id)
        .order_by(SavedSearch.created_at.desc())
        .limit(100)
    )
    return [_out(row) for row in rows.all()]


async def update_saved_search(
    db: AsyncSession, user: User, search_id: str, updates: dict[str, Any]
) -> SavedSearchOut:
    search = await _owned(db, user, search_id)
    if "name" in updates and updates["name"] is not None:
        search.name = str(updates["name"])
    if "filters" in updates and updates["filters"] is not None:
        search.filters = validate_filters(dict(updates["filters"]))
    if "min_score" in updates and updates["min_score"] is not None:
        search.min_score = float(updates["min_score"])
    if "alerts_enabled" in updates and updates["alerts_enabled"] is not None:
        search.alerts_enabled = bool(updates["alerts_enabled"])
    await db.commit()
    await db.refresh(search)
    return _out(search)


async def delete_saved_search(db: AsyncSession, user: User, search_id: str) -> None:
    search = await _owned(db, user, search_id)
    await db.delete(search)
    await db.commit()


async def _evaluate(db: AsyncSession, search: SavedSearch) -> EvaluateOut:
    search_id_str = str(search.id)
    search_name = str(search.name)
    user_id = str(search.user_id)
    stmt = (
        select(Match, Job)
        .join(Job, Match.job_id == Job.id)
        .where(
            Match.user_id == search.user_id,
            Match.score >= float(search.min_score),
            Match.status != MatchStatus.dismissed,
            Job.status == JobStatus.active,
        )
    )
    stmt = _apply_job_filters(stmt, dict(search.filters or {}))
    stmt = stmt.order_by(Match.score.desc()).limit(100)
    rows = (await db.execute(stmt)).all()

    already = {
        str(job_id)
        for job_id in (
            await db.scalars(
                select(SavedSearchAlert.job_id).where(
                    SavedSearchAlert.saved_search_id == search.id
                )
            )
        ).all()
    }
    # Capture plain values now: publishing commits and expires ORM objects.
    fresh = [
        (str(match.id), str(job.id), job.title, float(match.score))
        for match, job in rows
        if str(job.id) not in already
    ]

    search.last_run_at = _now()
    alerts_active = bool(search.alerts_enabled) and await get_environment_flag(
        db, "alerts"
    )
    if not alerts_active:
        await db.commit()
        return EvaluateOut(
            saved_search_id=search_id_str,
            candidates=len(rows),
            alerted=0,
            job_ids=[],
            last_run_at=search.last_run_at.isoformat() if search.last_run_at else None,
        )

    alerts: list[SavedSearchAlert] = []
    for match_id, job_id, _title, _score in fresh:
        alert = SavedSearchAlert(
            id=str(uuid4()),
            saved_search_id=str(search.id),
            user_id=user_id,
            job_id=job_id,
            match_id=match_id,
        )
        db.add(alert)
        alerts.append(alert)
    await db.flush()
    last_run_at = search.last_run_at
    await db.commit()

    alerted_ids: list[str] = []
    for alert, (match_id, job_id, title, score) in zip(alerts, fresh, strict=True):
        notification = await publish_notification(
            db,
            user_id=user_id,
            type="saved_search.match",
            title=f"New match for '{search_name}'",
            body=f"{title} ({round(score)}% fit)",
            payload={
                "saved_search_id": search_id_str,
                "job_id": job_id,
                "match_id": match_id,
                "score": score,
            },
        )
        if notification is not None:
            alert.notification_id = str(notification.id)
        alerted_ids.append(job_id)
    if alerts:
        await db.commit()

    return EvaluateOut(
        saved_search_id=search_id_str,
        candidates=len(rows),
        alerted=len(alerted_ids),
        job_ids=alerted_ids,
        last_run_at=last_run_at.isoformat() if last_run_at else None,
    )


async def evaluate_saved_search(
    db: AsyncSession, user: User, search_id: str
) -> EvaluateOut:
    search = await _owned(db, user, search_id)
    return await _evaluate(db, search)


async def evaluate_all_saved_searches(
    db: AsyncSession, *, user_id: str | None = None
) -> EvaluateAllOut:
    """Scheduler entrypoint: evaluate alerts-enabled searches (one user's if scoped)."""
    stmt = (
        select(SavedSearch.id)
        .where(SavedSearch.alerts_enabled.is_(True))
        .order_by(SavedSearch.created_at.asc())
        .limit(500)
    )
    if user_id is not None:
        stmt = stmt.where(SavedSearch.user_id == user_id)
    ids = list((await db.scalars(stmt)).all())
    total_candidates = 0
    total_alerted = 0
    evaluated = 0
    for search_id in ids:
        search = await db.get(SavedSearch, search_id)
        if search is None:
            continue
        await set_user_context(db, str(search.user_id))
        result = await _evaluate(db, search)
        evaluated += 1
        total_candidates += result.candidates
        total_alerted += result.alerted
    return EvaluateAllOut(
        searches_evaluated=evaluated, candidates=total_candidates, alerted=total_alerted
    )
