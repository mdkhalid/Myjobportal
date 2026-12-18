from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.agent.apply_service import get_attempt, start_apply
from app.modules.agent.clarifications import answer_clarification, list_clarifications
from app.modules.agent.live_view import (
    close_live_view,
    create_live_view,
    get_live_view_frame,
    live_view_input,
)
from app.modules.agent.schemas import (
    AgentRunCreateRequest,
    AgentRunDetailOut,
    AgentRunOut,
    ApplyAttemptCreateRequest,
    ApplyAttemptOut,
    ClarificationAnswerRequest,
    ClarificationOut,
    LiveViewCreateOut,
    LiveViewInputOut,
    LiveViewInputRequest,
)
from app.modules.agent.service import get_agent_run, list_agent_runs, run_matching_agent
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post("/match-runs", status_code=201, response_model=AgentRunDetailOut)
async def create_match_run_endpoint(
    payload: AgentRunCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AgentRunDetailOut:
    return await run_matching_agent(
        db, current_user, resume_id=payload.resume_id, limit=payload.limit
    )


@router.get("/match-runs", response_model=list[AgentRunOut])
async def list_match_runs_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AgentRunOut]:
    return await list_agent_runs(db, current_user, kind="match", limit=limit)


@router.post("/apply/attempts", status_code=201, response_model=ApplyAttemptOut)
async def create_apply_attempt_endpoint(
    payload: ApplyAttemptCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplyAttemptOut:
    return await start_apply(
        db,
        current_user,
        batch_id=payload.batch_id,
        item_id=payload.item_id,
        dry_run=payload.dry_run,
    )


@router.post(
    "/apply/attempts/{attempt_id}/live-view",
    status_code=201,
    response_model=LiveViewCreateOut,
)
async def create_live_view_endpoint(
    attempt_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> LiveViewCreateOut:
    data = await create_live_view(db, current_user, attempt_id)
    return LiveViewCreateOut(**data)


@router.get("/apply/attempts/{attempt_id}/live-view/frame")
async def live_view_frame_endpoint(
    attempt_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Response:
    frame = await get_live_view_frame(db, current_user, attempt_id)
    return Response(
        content=frame,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/apply/attempts/{attempt_id}/live-view/input", response_model=LiveViewInputOut)
async def live_view_input_endpoint(
    attempt_id: str,
    payload: LiveViewInputRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> LiveViewInputOut:
    data = await live_view_input(
        db,
        current_user,
        attempt_id,
        action=payload.action,
        field=payload.field,
        value=payload.value,
        url=payload.url,
    )
    return LiveViewInputOut(**data)


@router.delete("/apply/attempts/{attempt_id}/live-view", status_code=204)
async def close_live_view_endpoint(
    attempt_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await close_live_view(db, current_user, attempt_id)


@router.get("/apply/attempts/{attempt_id}", response_model=ApplyAttemptOut)
async def get_apply_attempt_endpoint(
    attempt_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplyAttemptOut:
    return await get_attempt(db, current_user, attempt_id)


@router.get("/match-runs/{run_id}", response_model=AgentRunDetailOut)
async def get_match_run_endpoint(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AgentRunDetailOut:
    return await get_agent_run(db, current_user, run_id)


@router.get("/clarifications", response_model=list[ClarificationOut])
async def list_clarifications_endpoint(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[ClarificationOut]:
    return await list_clarifications(db, current_user, status=status, limit=limit)


@router.post("/clarifications/{clarification_id}/answer", response_model=ClarificationOut)
async def answer_clarification_endpoint(
    clarification_id: str,
    payload: ClarificationAnswerRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ClarificationOut:
    return await answer_clarification(db, current_user, clarification_id, payload.answer)
