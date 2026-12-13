from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.jobs.schemas import JobDetailOut, JobPageOut
from app.modules.jobs.service import dismiss_job, get_job, search_jobs, set_saved
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/jobs", tags=["jobs"])


async def _optional_user(
    db: AsyncSession = Depends(get_db),
    authorization: str | None = None,
) -> User | None:
    _ = (db, authorization)
    return None


@router.get("", response_model=JobPageOut)
async def list_jobs_endpoint(
    q: str | None = Query(default=None),
    region: str | None = Query(default=None),
    country: str | None = Query(default=None),
    remote_type: str | None = Query(default=None),
    employment_type: str | None = Query(default=None),
    seniority: str | None = Query(default=None),
    salary_min: int | None = Query(default=None),
    posted_within_days: int | None = Query(default=None),
    sort: str = Query(default="recent"),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> JobPageOut:
    return await search_jobs(
        db,
        current_user,
        q=q,
        region=region,
        country=country,
        remote_type=remote_type,
        employment_type=employment_type,
        seniority=seniority,
        salary_min=salary_min,
        posted_within_days=posted_within_days,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )


@router.get("/saved", response_model=JobPageOut)
async def saved_jobs_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> JobPageOut:
    return await search_jobs(db, current_user, limit=100)


@router.get("/{job_id}", response_model=JobDetailOut)
async def job_detail_endpoint(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> JobDetailOut:
    return await get_job(db, current_user, job_id)


@router.post("/{job_id}/save", status_code=204)
async def save_job_endpoint(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await set_saved(db, current_user, job_id, True)


@router.delete("/{job_id}/save", status_code=204)
async def unsave_job_endpoint(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await set_saved(db, current_user, job_id, False)


@router.post("/{job_id}/dismiss", status_code=204)
async def dismiss_job_endpoint(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await dismiss_job(db, current_user, job_id)
