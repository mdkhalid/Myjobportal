from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.matching.schemas import MatchOut, MatchPageOut, MatchRunRequest
from app.modules.matching.service import get_match, list_matches, run_matching, set_feedback
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/matches", tags=["matches"])


@router.get("", response_model=MatchPageOut)
async def list_matches_endpoint(
    min_score: float | None = Query(default=None),
    status: str | None = Query(default=None),
    sort: str = Query(default="score"),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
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


@router.get("/{match_id}", response_model=MatchOut)
async def get_match_endpoint(
    match_id: str,
    db: AsyncSession = Depends(get_db),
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
