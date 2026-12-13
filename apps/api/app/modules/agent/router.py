from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.agent.schemas import AgentRunCreateRequest, AgentRunDetailOut, AgentRunOut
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


@router.get("/match-runs/{run_id}", response_model=AgentRunDetailOut)
async def get_match_run_endpoint(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AgentRunDetailOut:
    return await get_agent_run(db, current_user, run_id)
