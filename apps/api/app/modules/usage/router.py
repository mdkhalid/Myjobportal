from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.usage import service
from app.modules.usage.schemas import (
    AdminUsageOut,
    QuotaOverrideOut,
    QuotaOverrideRequest,
    UsageMeOut,
)
from app.modules.users.router import get_current_user_obj, get_read_db_for_current_user

router = APIRouter(prefix="/usage", tags=["usage"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/me", response_model=UsageMeOut)
async def get_my_usage(
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> UsageMeOut:
    return await service.get_user_usage(db, current_user)


@admin_router.get("/llm/usage", response_model=AdminUsageOut)
async def get_admin_usage(
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
    *,
    date_from: str | None = Query(default=None, description="Filter start date (ISO, inclusive)"),
    date_to: str | None = Query(default=None, description="Filter end date (ISO, inclusive)"),
    group_by: str | None = Query(
        default=None,
        description="Group by: model, purpose, user, daily",
    ),
) -> AdminUsageOut:
    return await service.get_admin_usage(db, current_user)


@admin_router.post("/users/{user_id}/quota", response_model=QuotaOverrideOut)
async def set_user_quota(
    user_id: str,
    payload: QuotaOverrideRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> QuotaOverrideOut:
    return await service.upsert_override(db, current_user, user_id, payload.overrides)


@admin_router.delete("/users/{user_id}/quota", status_code=204)
async def clear_user_quota(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await service.delete_override(db, current_user, user_id)
