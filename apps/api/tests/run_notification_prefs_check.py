from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import Notification, NotificationPreference, User
from app.db.session import async_session_factory
from app.modules.notifications.service import (
    _is_quiet_hours,
    preferences_to_dict,
    publish_notification,
    send_match_digests,
    update_preferences,
)


async def main() -> None:
    async with async_session_factory() as db:
        # create user
        user = User(
            email=f"notif-{int(datetime.now().timestamp()*1000)}@example.com",
            password_hash="x",
            full_name="Notif Check",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

        # defaults
        pref = NotificationPreference(user_id=str(user.id))
        db.add(pref)
        await db.commit()
        await db.refresh(pref)
        d = preferences_to_dict(pref)
        assert d["digest_frequency"] == "off"
        assert d["channels"]["saved_search.match"]["in_app"] is True

        # update
        pref = await update_preferences(
            db,
            user,
            data={
                "digest_frequency": "daily",
                "quiet_hours_enabled": True,
                "quiet_hours_start": 0,
                "quiet_hours_end": 23,
                "quiet_hours_timezone": "UTC",
                "channels": {"saved_search.match": {"in_app": False, "email": False}},
            },
        )
        assert pref.digest_frequency == "daily"
        assert pref.quiet_hours_enabled is True
        assert pref.channels["saved_search.match"]["in_app"] is False

        # 0-23 covers the whole day (start==end would be treated as disabled).
        assert _is_quiet_hours(pref, datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)) is True

        # publish with in_app disabled => no notification row
        n = await publish_notification(
            db,
            user_id=str(user.id),
            type="saved_search.match",
            title="New match",
            body="Body",
            payload={"job_id": "j1"},
        )
        assert n is None
        rows = list(
            (
                await db.scalars(select(Notification).where(Notification.user_id == user.id))
            ).all()
        )
        assert rows == []

        # enable in_app, keep quiet hours on => row created (SSE suppressed, not asserted)
        pref = await update_preferences(
            db,
            user,
            data={"channels": {"saved_search.match": {"in_app": True, "email": False}}},
        )
        n2 = await publish_notification(
            db,
            user_id=str(user.id),
            type="saved_search.match",
            title="New match 2",
            body="Body",
            payload={"job_id": "j2"},
        )
        assert n2 is not None
        await db.refresh(n2)
        assert n2.email_sent_at is None

        # digest: mark as emailed (monkeypatch send_email)
        sent: list[dict[str, str]] = []

        async def fake_send_email(**kwargs):  # type: ignore[no-untyped-def]
            sent.append({k: str(v) for k, v in kwargs.items()})

        import app.modules.notifications.service as svc

        orig = svc.send_email
        svc.send_email = fake_send_email  # type: ignore[assignment]
        try:
            # turn quiet hours off so it's not confusing; digest uses pref.digest_frequency
            pref = await update_preferences(
                db, user, data={"quiet_hours_enabled": False, "digest_frequency": "daily"}
            )
            result = await send_match_digests(db, now=datetime.now(timezone.utc))
        finally:
            svc.send_email = orig  # type: ignore[assignment]

        assert result["emails_sent"] == 1
        assert result["notifications_marked"] >= 1
        assert len(sent) == 1
        assert "new job match" in sent[0]["subject"].lower()
        await db.refresh(n2)
        assert n2.email_sent_at is not None

        print("notification prefs check ok")


if __name__ == "__main__":
    asyncio.run(main())
