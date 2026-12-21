from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import create_access_token, hash_password
from app.db.models import (
    Application,
    ApplicationEvent,
    AppMethod,
    AppStatus,
    Batch,
    BatchItem,
    BatchStatus,
    Job,
    User,
    UserRole,
    UserStatus,
)
from app.db.session import _async_dsn, get_db
from app.main import app
from app.modules.agent.apply_service import _checklist
from app.modules.applications.service import kill_application, schedule_followup, update_application


async def _scenario() -> None:
    suffix = uuid.uuid4().hex[:8]
    # Isolated engine + get_db override: the shared pooled connections belong
    # to the TestClient's loop during a full-suite run.
    engine = create_async_engine(
        _async_dsn(get_settings().database_url), poolclass=NullPool
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _test_db():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _test_db
    async with factory() as db:
        user = User(
            email=f"kill-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Kill Switch Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        job = Job(
            title="Kill Test Job",
            description="A job for kill-switch checks.",
            apply_url="https://example.com/apply",
            canonical_url=f"https://example.com/jobs/{suffix}",
            content_hash=f"kill-job-{suffix}",
        )
        db.add_all([user, job])
        await db.flush()

        now = datetime.now(timezone.utc)
        application = Application(
            user_id=str(user.id),
            job_id=str(job.id),
            status=AppStatus.submitted,
            method=AppMethod.manual,
            applied_at=now,
            next_action_at=now + timedelta(days=1),
        )
        batch = Batch(user_id=str(user.id), status=BatchStatus.draft)
        db.add_all([application, batch])
        await db.flush()
        item = BatchItem(
            batch_id=str(batch.id), user_id=str(user.id), job_id=str(job.id)
        )
        db.add(item)
        await db.commit()
        await db.refresh(application)

        # Killing via the API clears the scheduled followup and records audit.
        token = create_access_token(str(user.id))
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            response = await client.post(
                f"/api/v1/applications/{application.id}/kill",
                json={"reason": "user pressed stop"},
                headers={"Authorization": f"Bearer {token}"},
            )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "killed"
        assert body["killed_at"] is not None
        assert body["next_action_at"] is None

        await db.refresh(application)
        assert application.status == AppStatus.killed
        assert application.killed_at is not None

        events = (
            await db.scalars(
                select(ApplicationEvent)
                .where(ApplicationEvent.application_id == application.id)
                .order_by(ApplicationEvent.id)
            )
        ).all()
        killed = [e for e in events if e.type == "killed"]
        assert len(killed) == 1
        assert killed[0].payload["reason"] == "user pressed stop"
        assert killed[0].payload["killed_by"] == str(user.id)

        # Followups are disabled and the status is terminal.
        try:
            await schedule_followup(
                db, user, str(application.id), (now + timedelta(days=2)).isoformat()
            )
        except ApiError as exc:
            assert exc.status_code == 409 and exc.code == "APPLICATION_KILLED"
        else:
            raise AssertionError("followup must be blocked on a killed application")

        try:
            await update_application(
                db,
                user,
                str(application.id),
                status="submitted",
                note=None,
                next_action_at=None,
                notes=None,
            )
        except ApiError as exc:
            assert exc.status_code == 409 and exc.code == "INVALID_STATE"
        else:
            raise AssertionError("killed must be terminal")

        # Idempotent: a second kill adds no extra audit event.
        await kill_application(db, user, str(application.id))
        events_after = (
            await db.scalars(
                select(ApplicationEvent).where(
                    ApplicationEvent.application_id == application.id,
                    ApplicationEvent.type == "killed",
                )
            )
        ).all()
        assert len(events_after) == 1

        # Unattended apply preflight fails closed for killed applications.
        checks, violations = await _checklist(
            db, user, batch, item, job, None, dry_run=True, driver_configured=False
        )
        assert checks["application_not_killed"] is False
        assert "application_killed" in violations

    app.dependency_overrides.clear()
    await engine.dispose()


def test_kill_switch_blocks_followups_and_unattended_apply() -> None:
    asyncio.run(_scenario())
