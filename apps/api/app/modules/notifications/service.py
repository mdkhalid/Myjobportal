from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Notification, NotificationPreference, User
from app.modules.notifications.email import send_email

logger = logging.getLogger(__name__)

# Per-type defaults. Missing types fall back to DEFAULT_CHANNEL.
DEFAULT_CHANNEL = {"in_app": True, "email": False}
CHANNEL_DEFAULTS: dict[str, dict[str, bool]] = {
    "saved_search.match": {"in_app": True, "email": False},  # email via digest
    "match.completed": {"in_app": True, "email": False},
    "generation.completed": {"in_app": True, "email": True},  # transactional
    "memory.export.completed": {"in_app": True, "email": False},
    "agent.match.completed": {"in_app": True, "email": False},
    "agent.clarification.required": {"in_app": True, "email": False},
    "batch.completed": {"in_app": True, "email": False},
    "handoff.required": {"in_app": True, "email": False},
}
# Security emails are never disabled.
SECURITY_TYPES = {"verify_email", "password_reset"}
# Types whose email is delivered by digest (not immediately on publish).
DIGEST_EMAIL_TYPES = {"saved_search.match"}


def _default_channels() -> dict[str, dict[str, bool]]:
    # Expose defaults for all known non-security types.
    return {k: dict(v) for k, v in CHANNEL_DEFAULTS.items()}


def _resolve_channel(
    ntype: str, prefs: NotificationPreference | None
) -> dict[str, bool]:
    if ntype in SECURITY_TYPES:
        return {"in_app": False, "email": True}
    defaults = CHANNEL_DEFAULTS.get(ntype, DEFAULT_CHANNEL)
    if prefs is None:
        return dict(defaults)
    raw = (prefs.channels or {}).get(ntype)
    if not isinstance(raw, dict):
        return dict(defaults)
    return {
        "in_app": bool(raw.get("in_app", defaults["in_app"])),
        "email": bool(raw.get("email", defaults["email"])),
    }


def _is_quiet_hours(prefs: NotificationPreference | None, now: datetime) -> bool:
    if prefs is None or not prefs.quiet_hours_enabled:
        return False
    tz_name = prefs.quiet_hours_timezone or "UTC"
    try:
        local = now.astimezone(ZoneInfo(tz_name))
    except (ZoneInfoNotFoundError, ValueError):
        local = now.astimezone(timezone.utc)
    hour = local.hour
    start = int(prefs.quiet_hours_start)
    end = int(prefs.quiet_hours_end)
    if start == end:
        return False  # zero-width window
    if start < end:
        return start <= hour < end
    # wraps midnight, e.g. 22 -> 8
    return hour >= start or hour < end


async def get_preferences(
    db: AsyncSession, user: User
) -> NotificationPreference:
    pref = await db.get(NotificationPreference, str(user.id))
    if pref is not None:
        return pref
    pref = NotificationPreference(user_id=str(user.id))
    db.add(pref)
    await db.commit()
    await db.refresh(pref)
    return pref


async def update_preferences(
    db: AsyncSession, user: User, *, data: dict[str, Any]
) -> NotificationPreference:
    pref = await db.get(NotificationPreference, str(user.id))
    if pref is None:
        pref = NotificationPreference(user_id=str(user.id))
        db.add(pref)
        await db.flush()

    if "channels" in data and data["channels"] is not None:
        # Merge per-type so unspecified types keep existing overrides/defaults.
        merged = dict(pref.channels or {})
        for k, v in data["channels"].items():
            if k in SECURITY_TYPES:
                continue  # cannot override security
            merged[k] = {"in_app": bool(v["in_app"]), "email": bool(v["email"])}
        pref.channels = merged
    if "digest_frequency" in data and data["digest_frequency"] is not None:
        pref.digest_frequency = str(data["digest_frequency"])
    if "quiet_hours_enabled" in data and data["quiet_hours_enabled"] is not None:
        pref.quiet_hours_enabled = bool(data["quiet_hours_enabled"])
    if "quiet_hours_start" in data and data["quiet_hours_start"] is not None:
        pref.quiet_hours_start = int(data["quiet_hours_start"])
    if "quiet_hours_end" in data and data["quiet_hours_end"] is not None:
        pref.quiet_hours_end = int(data["quiet_hours_end"])
    if "quiet_hours_timezone" in data and data["quiet_hours_timezone"] is not None:
        # Store the requested IANA timezone; evaluation falls back to UTC if unavailable.
        pref.quiet_hours_timezone = str(data["quiet_hours_timezone"]).strip() or "UTC"
    if "email_unsubscribed" in data and data["email_unsubscribed"] is not None:
        pref.email_unsubscribed_at = (
            datetime.now(timezone.utc) if data["email_unsubscribed"] else None
        )

    await db.commit()
    await db.refresh(pref)
    return pref


def preferences_to_dict(pref: NotificationPreference) -> dict[str, Any]:
    channels = _default_channels()
    for k, v in (pref.channels or {}).items():
        if isinstance(v, dict) and k in channels:
            channels[k] = {
                "in_app": bool(v.get("in_app", channels[k]["in_app"])),
                "email": bool(v.get("email", channels[k]["email"])),
            }
        elif isinstance(v, dict):
            channels[k] = {
                "in_app": bool(v.get("in_app", True)),
                "email": bool(v.get("email", False)),
            }
    return {
        "channels": channels,
        "digest_frequency": pref.digest_frequency,
        "quiet_hours_enabled": pref.quiet_hours_enabled,
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
        "quiet_hours_timezone": pref.quiet_hours_timezone,
        "email_unsubscribed": pref.email_unsubscribed_at is not None,
    }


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
) -> Notification | None:
    """Create an in-app notification (if enabled) and/or send an email.

    Returns the persisted Notification when an in-app row was created, else
    None. Callers that don't need the row can ignore the return value.
    """
    prefs = await db.get(NotificationPreference, user_id)
    channel = _resolve_channel(type, prefs)
    now = datetime.now(timezone.utc)
    quiet = _is_quiet_hours(prefs, now)

    notification: Notification | None = None
    if channel["in_app"]:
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

        # Respect quiet hours: persist for the bell, but suppress real-time push.
        if not quiet:
            event = {
                "id": str(notification.id),
                "type": type,
                "title": title,
                "body": body,
                "payload": payload or {},
                "created_at": notification.created_at.isoformat()
                if notification.created_at
                else now.isoformat(),
            }
            await publish_event(user_id, event)

    # Immediate transactional email (not digest types, not quiet hours, not unsubscribed).
    if (
        channel["email"]
        and type not in DIGEST_EMAIL_TYPES
        and not quiet
        and (type in SECURITY_TYPES or prefs is None or prefs.email_unsubscribed_at is None)
    ):
        user = await db.get(User, user_id)
        if user is not None and user.email:
            try:
                await send_email(
                    to=user.email,
                    subject=f"[MyJobPortal] {title}",
                    text_body=_render_transactional_text(title=title, body=body),
                )
                if notification is not None:
                    notification.email_sent_at = now
                    await db.commit()
            except Exception:
                logger.warning("notification_email_failed type=%s user_id=%s", type, user_id)

    return notification


def _render_transactional_text(*, title: str, body: str | None) -> str:
    lines = [title, ""]
    if body:
        lines.append(body)
        lines.append("")
    lines.append("? MyJobPortal")
    return "\n".join(lines)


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




def _unsubscribe_token(user_id: str) -> str:
    secret = get_settings().secret_key.encode("utf-8")
    mac = hmac.new(secret, f"unsubscribe:{user_id}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{user_id}.{mac}"


def verify_unsubscribe_token(token: str) -> str | None:
    if "." not in token:
        return None
    user_id, mac = token.rsplit(".", 1)
    expected = _unsubscribe_token(user_id).split(".", 1)[1]
    if not hmac.compare_digest(mac, expected):
        return None
    return user_id


def unsubscribe_url(user_id: str) -> str:
    base = get_settings().api_base_url.rstrip("/")
    return f"{base}/api/v1/notifications/unsubscribe?token={_unsubscribe_token(user_id)}"


def _render_digest_text(*, user_name: str, items: list[Notification], unsub_url: str) -> str:
    lines = [f"Hi {user_name},", "", f"You have {len(items)} new job match(es):", ""]
    for n in items[:25]:
        lines.append(f"- {n.title}")
        if n.body:
            lines.append(f"  {n.body}")
    if len(items) > 25:
        lines.append(f"- ...and {len(items) - 25} more")
    lines.extend(
        [
            "",
            "Open MyJobPortal to review and apply.",
            "",
            "? MyJobPortal",
            f"Unsubscribe from non-security emails: {unsub_url}",
        ]
    )
    return "\n".join(lines)


async def send_match_digests(db: AsyncSession, *, now: datetime | None = None) -> dict[str, int]:
    """Send digest emails for new saved-search matches (F-NOTIF-03/04).

    Picks users with digest_frequency daily/weekly who are not unsubscribed,
    groups unsent saved_search.match notifications within the window, sends one
    email, and marks notifications email_sent_at.
    """
    from app.db.session import set_user_context

    now = now or datetime.now(timezone.utc)
    prefs_rows = list(
        (
            await db.scalars(
                select(NotificationPreference).where(
                    NotificationPreference.digest_frequency.in_(["daily", "weekly"]),
                    NotificationPreference.email_unsubscribed_at.is_(None),
                )
            )
        ).all()
    )

    users_scanned = 0
    emails_sent = 0
    notifications_marked = 0
    for pref in prefs_rows:
        users_scanned += 1
        await set_user_context(db, pref.user_id)
        window_days = 1 if pref.digest_frequency == "daily" else 7
        cutoff = now.timestamp() - (window_days * 86400)
        cutoff_dt = datetime.fromtimestamp(cutoff, tz=timezone.utc)
        rows = list(
            (
                await db.scalars(
                    select(Notification)
                    .where(
                        Notification.user_id == pref.user_id,
                        Notification.type.in_(list(DIGEST_EMAIL_TYPES)),
                        Notification.email_sent_at.is_(None),
                        Notification.created_at >= cutoff_dt,
                    )
                    .order_by(Notification.created_at.desc())
                    .limit(50)
                )
            ).all()
        )
        if not rows:
            continue
        user = await db.get(User, pref.user_id)
        if user is None or not user.email:
            continue
        # Respect per-type email channel being explicitly disabled.
        channel = _resolve_channel("saved_search.match", pref)
        if not channel["email"] and pref.digest_frequency == "off":
            continue
        # Digest frequency acts as the opt-in; send unless unsubscribed.
        try:
            await send_email(
                to=user.email,
                subject=f"[MyJobPortal] {len(rows)} new job match(es)",
                text_body=_render_digest_text(
                    user_name=user.full_name or "there",
                    items=rows,
                    unsub_url=unsubscribe_url(pref.user_id),
                ),
            )
        except Exception:
            logger.warning("digest_email_failed user_id=%s", pref.user_id)
            continue
        for n in rows:
            n.email_sent_at = now
        await db.commit()
        emails_sent += 1
        notifications_marked += len(rows)

    return {
        "users_scanned": users_scanned,
        "emails_sent": emails_sent,
        "notifications_marked": notifications_marked,
    }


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
