import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.agent.apply_service import handoff
from app.modules.agent.schemas import ApplyAttemptOut, HandoffRequest
from app.modules.batches.schemas import BatchCreateRequest, BatchDetailOut, BatchOut
from app.modules.batches.service import (
    cancel_batch,
    create_batch,
    get_batch,
    list_batches,
    pause_batch,
    retry_failed_items,
    retry_item,
    start_batch,
)
from app.modules.notifications.service import stream_events
from app.modules.users.router import get_current_user_obj, get_read_db_for_current_user

router = APIRouter(prefix="/batches", tags=["batches"])


@router.post("", status_code=201, response_model=BatchDetailOut)
async def create_batch_endpoint(
    payload: BatchCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await create_batch(db, current_user, payload)


@router.get("", response_model=list[BatchOut])
async def list_batches_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> list[BatchOut]:
    return await list_batches(db, current_user, limit=limit)


@router.get("/{batch_id}", response_model=BatchDetailOut)
async def get_batch_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await get_batch(db, current_user, batch_id)


@router.post("/{batch_id}/start", response_model=BatchDetailOut)
async def start_batch_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await start_batch(db, current_user, batch_id)


@router.post("/{batch_id}/pause", response_model=BatchDetailOut)
async def pause_batch_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await pause_batch(db, current_user, batch_id)


@router.post("/{batch_id}/resume", response_model=BatchDetailOut)
async def resume_batch_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await start_batch(db, current_user, batch_id)


@router.post("/{batch_id}/cancel", response_model=BatchDetailOut)
async def cancel_batch_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await cancel_batch(db, current_user, batch_id)


@router.post("/{batch_id}/retry-failed", response_model=BatchDetailOut)
async def retry_failed_items_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await retry_failed_items(db, current_user, batch_id)


@router.post("/{batch_id}/items/{item_id}/retry", response_model=BatchDetailOut)
async def retry_item_endpoint(
    batch_id: str,
    item_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BatchDetailOut:
    return await retry_item(db, current_user, batch_id, item_id)


@router.post(
    "/{batch_id}/handoff/{item_id}", response_model=ApplyAttemptOut
)
async def handoff_endpoint(
    batch_id: str,
    item_id: str,
    payload: HandoffRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ApplyAttemptOut:
    return await handoff(
        db,
        current_user,
        batch_id=batch_id,
        item_id=item_id,
        answers=payload.answers,
        consent_to_reuse_answers=payload.consent_to_reuse_answers,
    )


@router.get("/{batch_id}/stream")
async def stream_batch_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> StreamingResponse:
    detail = await get_batch(db, current_user, batch_id)
    snapshot = {
        "type": "batch.snapshot",
        "batch_id": batch_id,
        "status": detail.status,
        "counts": {
            "queued": detail.queued,
            "running": detail.running,
            "succeeded": detail.succeeded,
            "failed": detail.failed,
            "skipped": detail.skipped,
            "awaiting_user": detail.awaiting_user,
        },
    }

    async def generate() -> AsyncIterator[str]:
        yield f"data: {json.dumps(snapshot)}\n\n"
        async for event in stream_events(str(current_user.id)):
            if event.get("_heartbeat"):
                yield ": heartbeat\n\n"
                continue
            if str(event.get("type", "")).startswith("batch."):
                yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")
