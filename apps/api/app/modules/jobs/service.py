from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ApiError
from app.db.models import (
    Company,
    EmploymentType,
    Job,
    JobSource,
    JobStatus,
    Match,
    MatchStatus,
    RemoteType,
    Seniority,
    User,
)
from app.modules.jobs.schemas import CompanyOut, JobCardOut, JobDetailOut, JobPageOut
from app.modules.memory.preferences import record_preference_signal


def _encode_cursor(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode()


def _decode_cursor(cursor: str | None) -> dict[str, Any]:
    if not cursor:
        return {}
    try:
        raw = base64.urlsafe_b64decode(cursor.encode())
        decoded: dict[str, Any] = json.loads(raw.decode())
        return decoded
    except Exception:
        return {}


def _salary_out(job: Job) -> dict[str, Any] | None:
    if job.salary_min is None and job.salary_max is None:
        return None
    return {
        "min": job.salary_min,
        "max": job.salary_max,
        "currency": job.salary_currency,
        "period": job.salary_period,
    }


def _company_out(company: Company | None) -> CompanyOut:
    if company is None:
        return CompanyOut(name="")
    return CompanyOut(id=str(company.id), name=company.name, logo_url=company.logo_url)


def _card(job: Job, saved_ids: set[str]) -> JobCardOut:
    return JobCardOut(
        id=str(job.id),
        title=job.title,
        company=_company_out(job.company),
        location=job.location,
        country=job.country,
        region=job.region,
        remote_type=job.remote_type.value
        if isinstance(job.remote_type, RemoteType)
        else str(job.remote_type),
        employment_type=(
            job.employment_type.value
            if isinstance(job.employment_type, EmploymentType)
            else str(job.employment_type)
        ),
        seniority=job.seniority.value
        if isinstance(job.seniority, Seniority)
        else str(job.seniority),
        salary=_salary_out(job),
        posted_at=job.posted_at.isoformat() if job.posted_at else None,
        tags=list(job.tags or []),
        is_saved=str(job.id) in saved_ids,
    )


async def _saved_job_ids(db: AsyncSession, user: User | None) -> set[str]:
    if user is None:
        return set()
    rows = await db.scalars(
        select(Match.job_id).where(Match.user_id == user.id, Match.status == MatchStatus.saved)
    )
    return {str(r) for r in rows.all()}


async def search_jobs(
    db: AsyncSession,
    user: User | None,
    *,
    q: str | None = None,
    region: str | None = None,
    country: str | None = None,
    remote_type: str | None = None,
    employment_type: str | None = None,
    seniority: str | None = None,
    salary_min: int | None = None,
    posted_within_days: int | None = None,
    sort: str = "recent",
    limit: int = 20,
    cursor: str | None = None,
) -> JobPageOut:
    limit = max(1, min(limit, 100))
    stmt = (
        select(Job)
        .where(Job.status == JobStatus.active)
        .options(selectinload(Job.company))
        .order_by(Job.posted_at.desc().nullslast(), Job.created_at.desc())
    )

    conditions: list[Any] = []
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(
            func.lower(Job.title).like(pattern.lower())
            | func.lower(Job.description).like(pattern.lower())
        )
    if region and region != "both":
        conditions.append(Job.region == region)
    if country:
        conditions.append(Job.country == country.upper())
    if remote_type:
        conditions.append(Job.remote_type == RemoteType(remote_type))
    if employment_type:
        conditions.append(Job.employment_type == EmploymentType(employment_type))
    if seniority:
        conditions.append(Job.seniority == Seniority(seniority))
    if salary_min is not None:
        conditions.append(Job.salary_max >= salary_min)
    if posted_within_days is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=posted_within_days)
        conditions.append(Job.posted_at >= cutoff)

    cursor_data = _decode_cursor(cursor)
    if cursor_data.get("posted_at"):
        try:
            posted = datetime.fromisoformat(str(cursor_data["posted_at"]))
            conditions.append(Job.posted_at < posted)
        except ValueError:
            pass

    if conditions:
        stmt = stmt.where(and_(*conditions))

    rows = (await db.scalars(stmt.limit(limit + 1))).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    saved_ids = await _saved_job_ids(db, user)
    items = [_card(job, saved_ids) for job in page_rows]

    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = _encode_cursor(
            {"posted_at": last.posted_at.isoformat() if last.posted_at else None}
        )

    return JobPageOut(items=items, next_cursor=next_cursor, has_more=has_more)


async def get_job(db: AsyncSession, user: User | None, job_id: str) -> JobDetailOut:
    job = await db.scalar(
        select(Job).where(Job.id == job_id).options(selectinload(Job.company))
    )
    if job is None:
        job = await db.get(Job, job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found.")

    saved_ids = await _saved_job_ids(db, user)
    card = _card(job, saved_ids)
    source_name = None
    if job.source_id:
        source = await db.get(JobSource, job.source_id)
        source_name = source.name if source else None

    return JobDetailOut(
        **card.model_dump(),
        description=job.description,
        description_html=job.description_html,
        apply_url=job.apply_url,
        source=source_name,
        first_seen_at=job.first_seen_at.isoformat() if job.first_seen_at else None,
    )


async def _company_name(db: AsyncSession, job: Job) -> str | None:
    if not job.company_id:
        return None
    company = await db.get(Company, job.company_id)
    return company.name if company else None


async def set_saved(db: AsyncSession, user: User, job_id: str, saved: bool) -> None:
    job = await db.get(Job, job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found.")
    match = await db.scalar(select(Match).where(Match.user_id == user.id, Match.job_id == job_id))
    if match is None:
        if not saved:
            return
        raise ApiError(404, "NOT_FOUND", "Save a job from your matches first.")
    match.status = MatchStatus.saved if saved else MatchStatus.viewed
    await record_preference_signal(
        db, user, job, "saved" if saved else "unsaved", company_name=await _company_name(db, job)
    )
    await db.commit()


async def dismiss_job(db: AsyncSession, user: User, job_id: str) -> None:
    match = await db.scalar(select(Match).where(Match.user_id == user.id, Match.job_id == job_id))
    if match is None:
        return
    match.status = MatchStatus.dismissed
    job = await db.get(Job, job_id)
    if job is not None:
        await record_preference_signal(
            db, user, job, "dismissed", company_name=await _company_name(db, job)
        )
    await db.commit()
