from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.career.agent import get_career_plan
from app.modules.career.interview import get_interview_prep
from app.modules.career.salary import get_salary_insights
from app.modules.career.schemas import (
    CareerPlanOut,
    InterviewPrepOut,
    SalaryInsightsOut,
    SkillRoadmapOut,
)
from app.modules.career.service import get_skill_roadmap
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/career", tags=["career"])


@router.get("/plan", response_model=CareerPlanOut)
async def career_plan_endpoint(
    limit: int = Query(default=5, ge=1, le=5),
    currency: str = Query(default="USD"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> CareerPlanOut:
    return await get_career_plan(db, current_user, limit=limit, currency=currency)


@router.get("/interview-prep/{job_id}", response_model=InterviewPrepOut)
async def interview_prep_endpoint(
    job_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> InterviewPrepOut:
    return await get_interview_prep(db, current_user, job_id=job_id)


@router.get("/salary-insights", response_model=SalaryInsightsOut)
async def salary_insights_endpoint(
    currency: str = Query(default="USD"),
    title_contains: str | None = Query(default=None),
    region: str | None = Query(default=None),
    window_days: int = Query(default=180, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SalaryInsightsOut:
    return await get_salary_insights(
        db,
        currency=currency,
        title_contains=title_contains,
        region=region,
        window_days=window_days,
    )


@router.get("/skill-roadmap", response_model=SkillRoadmapOut)
async def skill_roadmap_endpoint(
    min_score: float | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
    match_limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SkillRoadmapOut:
    return await get_skill_roadmap(
        db, current_user, min_score=min_score, limit=limit, match_limit=match_limit
    )
