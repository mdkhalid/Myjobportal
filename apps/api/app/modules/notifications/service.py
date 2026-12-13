from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Notification, User


async def _redis_client() -> Any | None:
    try:
        import redis.asyncio as aioredis

        client: Any = aioredis.from_url(get_settings().redis_url, decode_responses=True)  # type: ignore[no-untyped-call]
        return client
    except Exception:
        return None


async def publish_notification(
    db: AsyncSession,
    *,
    user_id: str,
    type: str,
    title: str,
    body: str | None = None,
    payload: dict[str, Any] | None = None,
) -> Notification:
    notification = Notification(
        user_id=user_id,
        type=type,
        title=title,
        body=body,
        payload=payload or {},
    )
    db.add(notification)
    await db.commit()
    await db.refresh(notification)

    event = {
        "id": str(notification.id),
        "type": type,
        "title": title,
        "body": body,
        "payload": payload or {},
        "created_at": notification.created_at.isoformat()
        if notification.created_at
        else datetime.now(timezone.utc).isoformat(),
    }
    await publish_event(user_id, event)
    return notification


async def publish_event(user_id: str, event: dict[str, Any]) -> None:
    client = await _redis_client()
    if client is None:
        return
    try:
        channel = f"user:{user_id}:events"
        stream_key = f"user:{user_id}:stream"
        raw = json.dumps(event)
        await client.publish(channel, raw)
        await client.xadd(stream_key, {"data": raw}, maxlen=1000)
    except Exception:
        pass
    finally:
        try:
            await client.aclose()
        except Exception:
            pass


async def list_notifications(
    db: AsyncSession,
    user: User,
    *,
    unread_only: bool = False,
    limit: int = 20,
) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    stmt = stmt.order_by(Notification.created_at.desc()).limit(max(1, min(limit, 100)))
    return list((await db.scalars(stmt)).all())


async def mark_read(db: AsyncSession, user: User, ids: list[str]) -> None:
    if ids:
        await db.execute(
            update(Notification)
            .where(Notification.user_id == user.id, Notification.id.in_(ids))
            .values(read_at=datetime.now(timezone.utc))
        )
    else:
        await db.execute(
            update(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
            .values(read_at=datetime.now(timezone.utc))
        )
    await db.commit()


async def stream_events(
    user_id: str, last_event_id: str | None = None
) -> AsyncIterator[dict[str, Any]]:
    client = await _redis_client()
    if client is None:
        return
    stream_key = f"user:{user_id}:stream"
    channel = f"user:{user_id}:events"
    try:
        if last_event_id and last_event_id != "0":
            try:
                entries = await client.xrange(
                    stream_key, min=f"({last_event_id}", max="+", count=100
                )
                for entry_id, fields in entries or []:
                    raw = fields.get("data") if isinstance(fields, dict) else None
                    if raw:
                        event = json.loads(raw)
                        event["_stream_id"] = entry_id
                        yield event
            except Exception:
                pass

        pubsub = client.pubsub()
        await pubsub.subscribe(channel)
        try:
            while True:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=20.0)
                if message is None:
                    yield {"_heartbeat": True}
                    continue
                data = message.get("data")
                if isinstance(data, (bytes, bytearray)):
                    data = data.decode("utf-8", errors="ignore")
                if data:
                    yield json.loads(str(data))
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
    finally:
        try:
            await client.aclose()
        except Exception:
            pass
