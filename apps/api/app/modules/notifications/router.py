from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.notifications.schemas import MarkReadRequest, NotificationOut, NotificationPageOut
from app.modules.notifications.service import list_notifications, mark_read, stream_events
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationPageOut)
async def list_notifications_endpoint(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> NotificationPageOut:
    rows = await list_notifications(db, current_user, unread_only=unread_only, limit=limit)
    items = [
        NotificationOut(
            id=str(r.id),
            type=r.type,
            title=r.title,
            body=r.body,
            payload=dict(r.payload or {}),
            read_at=r.read_at.isoformat() if r.read_at else None,
            created_at=r.created_at.isoformat() if r.created_at else None,
        )
        for r in rows
    ]
    return NotificationPageOut(items=items, next_cursor=None, has_more=len(items) >= limit)


@router.post("/read", status_code=204)
async def mark_read_endpoint(
    payload: MarkReadRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await mark_read(db, current_user, payload.ids)


@router.get("/stream")
async def stream_endpoint(
    request: Request,
    current_user: User = Depends(get_current_user_obj),
) -> StreamingResponse:
    last_event_id = request.headers.get("Last-Event-ID")

    async def generator() -> AsyncIterator[str]:
        async for event in stream_events(str(current_user.id), last_event_id):
            if event.get("_heartbeat"):
                yield ": ping\n\n"
                continue
            event_type = str(event.get("type") or "message")
            stream_id = str(event.get("_stream_id") or event.get("id") or "")
            payload = {k: v for k, v in event.items() if not k.startswith("_")}
            yield f"event: {event_type}\nid: {stream_id}\ndata: {json.dumps(payload)}\n\n"

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
