from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.applications.schemas import (
    ApplicationCreateRequest,
    ApplicationOut,
    ApplicationUpdateRequest,
    EventOut,
    FollowupRequest,
    FollowupResponse,
    KillRequest,
)
from app.modules.applications.service import (
    create_application,
    get_application,
    kill_application,
    list_applications,
    list_events,
    schedule_followup,
    update_application,
)
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/applications", tags=["applications"])


@router.post("", status_code=201, response_model=ApplicationOut)
async def create_application_endpoint(
    payload: ApplicationCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplicationOut:
    app = await create_application(
        db,
        current_user,
        job_id=payload.job_id,
        resume_id=payload.resume_id,
        generation_id=payload.generation_id,
        method=payload.method,
        notes=payload.notes,
    )
    return await get_application(db, current_user, str(app.id))


@router.get("", response_model=list[ApplicationOut])
async def list_applications_endpoint(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[ApplicationOut]:
    return await list_applications(db, current_user, status=status, limit=limit)


@router.get("/{application_id}", response_model=ApplicationOut)
async def get_application_endpoint(
    application_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplicationOut:
    return await get_application(db, current_user, application_id)


@router.patch("/{application_id}", response_model=ApplicationOut)
async def patch_application_endpoint(
    application_id: str,
    payload: ApplicationUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplicationOut:
    return await update_application(
        db,
        current_user,
        application_id,
        status=payload.status,
        note=payload.note,
        next_action_at=payload.next_action_at,
        notes=payload.notes,
    )


@router.post("/{application_id}/kill", response_model=ApplicationOut)
async def kill_application_endpoint(
    application_id: str,
    payload: KillRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplicationOut:
    return await kill_application(
        db, current_user, application_id, reason=payload.reason if payload else None
    )


@router.get("/{application_id}/events", response_model=list[EventOut])
async def events_endpoint(
    application_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[EventOut]:
    rows = await list_events(db, current_user, application_id)
    return [
        EventOut(
            id=int(r.id),
            type=r.type,
            payload=dict(r.payload or {}),
            created_at=r.created_at.isoformat() if r.created_at else None,
        )
        for r in rows
    ]


@router.post("/{application_id}/followup", response_model=FollowupResponse, status_code=200)
async def followup_endpoint(
    application_id: str,
    payload: FollowupRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> FollowupResponse:
    result = await schedule_followup(db, current_user, application_id, payload.next_action_at)
    return FollowupResponse(
        application_id=result["application_id"],
        next_action_at=result["next_action_at"],
        monthly_applications_submitted=result["monthly_applications_submitted"],
        monthly_budget_remaining=result.get("monthly_budget_remaining"),
        budget_exceeded=result.get("budget_exceeded", False),
    )
