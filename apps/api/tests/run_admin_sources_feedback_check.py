from __future__ import annotations

import asyncio

from app.db.models import Job, JobSource, JobStatus, PreferenceSignal, User, UserRole
from app.db.session import async_session_factory
from app.modules.admin.service import get_feedback_summary, list_sources, patch_source


async def main() -> None:
    async with async_session_factory() as db:
        import uuid
        suf = uuid.uuid4().hex[:8]
        admin = User(
            email=f"srcadmin-{suf}@example.com",
            password_hash="x",
            full_name="Admin",
            role=UserRole.admin,
        )
        user = User(email=f"srcuser-{suf}@example.com", password_hash="x", full_name="User")
        source = JobSource(name=f"remotive-{suf}", type="api", config={}, enabled=True)
        db.add_all([admin, user, source])
        await db.commit()
        await db.refresh(admin)
        await db.refresh(user)
        await db.refresh(source)

        # a job and some feedback signals
        job = Job(
            source_id=source.id,
            title="Backend Engineer",
            description="desc",
            apply_url=f"https://example.com/jobs/{suf}/apply",
            canonical_url=f"https://example.com/jobs/{suf}",
            content_hash=f"h1-{suf}",
            status=JobStatus.active,
        )
        db.add(job)
        await db.flush()
        db.add_all([
            PreferenceSignal(
                user_id=user.id,
                job_id=job.id,
                action="saved",
                weight=0.6,
                features={"company": "Acme"},
            ),
            PreferenceSignal(
                user_id=user.id,
                job_id=job.id,
                action="dismissed",
                weight=-1.0,
                features={"company": "Globex"},
            ),
        ])
        await db.commit()

        sources = await list_sources(db, admin)
        row = next(s for s in sources if s.id == str(source.id))
        assert row.enabled is True
        assert row.job_count == 1
        assert row.active_job_count == 1

        patched = await patch_source(db, admin, str(source.id), enabled=False, ip="127.0.0.1")
        assert patched.enabled is False

        summary = await get_feedback_summary(db, admin, limit=10)
        actions = {t.action for t in summary.totals}
        assert "saved" in actions
        assert "dismissed" in actions
        assert any(c.company == "Acme" for c in summary.top_saved_companies)
        assert any(c.company == "Globex" for c in summary.top_dismissed_companies)

        print("admin sources feedback check ok")


if __name__ == "__main__":
    asyncio.run(main())
