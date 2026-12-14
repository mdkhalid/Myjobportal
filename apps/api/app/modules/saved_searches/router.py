from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.saved_searches.schemas import (
    EvaluateAllOut,
    EvaluateOut,
    SavedSearchCreateRequest,
    SavedSearchListOut,
    SavedSearchOut,
    SavedSearchPatchRequest,
)
from app.modules.saved_searches.service import (
    create_saved_search,
    delete_saved_search,
    evaluate_all_saved_searches,
    evaluate_saved_search,
    list_saved_searches,
    update_saved_search,
)
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/searches/saved", tags=["saved-searches"])


@router.get("", response_model=SavedSearchListOut)
async def list_saved_searches_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SavedSearchListOut:
    return SavedSearchListOut(items=await list_saved_searches(db, current_user))


@router.post("", status_code=201, response_model=SavedSearchOut)
async def create_saved_search_endpoint(
    payload: SavedSearchCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SavedSearchOut:
    return await create_saved_search(
        db,
        current_user,
        name=payload.name,
        filters=payload.filters,
        min_score=payload.min_score,
        alerts_enabled=payload.alerts_enabled,
    )


@router.patch("/{search_id}", response_model=SavedSearchOut)
async def patch_saved_search_endpoint(
    search_id: str,
    payload: SavedSearchPatchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SavedSearchOut:
    return await update_saved_search(
        db, current_user, search_id, payload.model_dump(exclude_unset=True)
    )


@router.delete("/{search_id}", status_code=204)
async def delete_saved_search_endpoint(
    search_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await delete_saved_search(db, current_user, search_id)


@router.post("/evaluate-all", response_model=EvaluateAllOut)
async def evaluate_all_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> EvaluateAllOut:
    return await evaluate_all_saved_searches(db, user_id=str(current_user.id))


@router.post("/{search_id}/evaluate", response_model=EvaluateOut)
async def evaluate_saved_search_endpoint(
    search_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> EvaluateOut:
    return await evaluate_saved_search(db, current_user, search_id)
