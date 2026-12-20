from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.matching.schemas import (
    MatchOut,
    MatchPageOut,
    MatchRunRequest,
    SkillGapsOut,
)
from app.modules.matching.service import (
    get_match,
    get_skill_gaps,
    list_matches,
    run_matching,
    set_feedback,
)
from app.modules.users.router import get_current_user_obj, get_read_db_for_current_user

router = APIRouter(prefix="/matches", tags=["matches"])


@router.get("", response_model=MatchPageOut)
async def list_matches_endpoint(
    min_score: float | None = Query(default=None),
    status: str | None = Query(default=None),
    sort: str = Query(default="score"),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> MatchPageOut:
    return await list_matches(
        db,
        current_user,
        min_score=min_score,
        status=status,
        sort=sort,
        limit=limit,
        cursor=cursor,
    )


@router.get("/skill-gaps", response_model=SkillGapsOut)
async def skill_gaps_endpoint(
    min_score: float | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
    match_limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> SkillGapsOut:
    return await get_skill_gaps(
        db, current_user, min_score=min_score, limit=limit, match_limit=match_limit
    )


@router.get("/{match_id}", response_model=MatchOut)
async def get_match_endpoint(
    match_id: str,
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> MatchOut:
    return await get_match(db, current_user, match_id)


@router.post("/run", status_code=202)
async def run_matches_endpoint(
    payload: MatchRunRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    result = await run_matching(db, current_user, resume_id=payload.resume_id)
    return {"task_id": result["task_id"], "status": "queued", **result}


@router.post("/{match_id}/feedback", status_code=204)
async def feedback_endpoint(
    match_id: str,
    payload: dict[str, object],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    action = str(payload.get("action") or "")
    await set_feedback(db, current_user, match_id, action)
