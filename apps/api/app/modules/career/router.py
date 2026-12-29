from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.career.schemas import SkillRoadmapOut
from app.modules.career.service import get_skill_roadmap
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/career", tags=["career"])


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
