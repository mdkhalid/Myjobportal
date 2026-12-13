import asyncio
import sys
import uuid

from sqlalchemy import select

from app.core.security import hash_password
from app.db.models import (
    ParseStatus,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.applications.service import (
    create_application,
    list_applications,
    update_application,
)
from app.modules.generation.service import request_generation
from app.modules.ingestion.service import ingest_source
from app.modules.matching.service import run_matching
from app.modules.resumes.parser import parse_resume_text
from tests.test_jobs import FakeAdapter


async def main() -> int:
    email = f"gen-{uuid.uuid4().hex[:8]}@example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Gen Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()
        text = (
            "Gen Tester\n"
            "gen@example.com\n"
            "Senior Backend Engineer with Python FastAPI PostgreSQL Redis Docker experience.\n"
            "Built APIs with FastAPI and PostgreSQL. Used Redis for caching.\n"
        )
        parsed = parse_resume_text(text)
        resume = Resume(
            user_id=user.id,
            kind=ResumeKind.master,
            title="cv.pdf",
            file_key=f"users/{user.id}/resumes/test/cv.pdf",
            file_mime="application/pdf",
            file_size=100,
            content_hash=uuid.uuid4().hex,
            parse_status=ParseStatus.parsed,
            parsed_json=parsed,
            version=1,
        )
        db.add(resume)
        await db.flush()
        db.add(UserProfile(user_id=user.id, skills=parsed.get("skills") or []))
        await db.commit()

        await ingest_source(db, "fake", adapter=FakeAdapter())
        await run_matching(db, user)

        job_row = await db.scalar(select(Resume).where(Resume.user_id == user.id))
        _ = job_row
        from app.db.models import Match

        match = await db.scalar(
            select(Match).where(Match.user_id == user.id).order_by(Match.score.desc())
        )
        if match is None:
            print("no match for generation", file=sys.stderr)
            return 1

        generation = await request_generation(
            db,
            user,
            job_id=str(match.job_id),
            resume_id=str(resume.id),
            gen_type="tailored_resume",
        )
        if generation.status.value != "succeeded":
            print(f"generation failed: {generation.error}", file=sys.stderr)
            return 1
        if not generation.pdf_key:
            print("missing pdf", file=sys.stderr)
            return 1

        app = await create_application(
            db,
            user,
            job_id=str(match.job_id),
            resume_id=str(resume.id),
            generation_id=str(generation.id),
            method="assisted",
            notes="Applied via generation check",
        )
        apps = await list_applications(db, user)
        if len(apps) < 1 or apps[0].status != "submitted":
            print(f"application tracker failed: {apps}", file=sys.stderr)
            return 1

        updated = await update_application(
            db,
            user,
            str(app.id),
            status="interview",
            note="Phone screen",
            next_action_at=None,
            notes=None,
        )
        if updated.status != "interview":
            print(f"status update failed: {updated.status}", file=sys.stderr)
            return 1

    print("generation check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
