import asyncio
import sys
import uuid

from app.core.security import hash_password
from app.db.models import User, UserProfile, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.ingestion.service import ingest_source
from app.modules.matching.service import list_matches, run_matching
from app.modules.resumes.parser import parse_resume_text
from tests.test_jobs import FakeAdapter


async def main() -> int:
    email = f"match-{uuid.uuid4().hex[:8]}@example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Match Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()
        text = (
            "Match Tester\n"
            "match@example.com\n"
            "Senior Backend Engineer with Python FastAPI PostgreSQL Redis Docker experience.\n"
            "Built APIs with FastAPI and PostgreSQL. Used Redis for caching.\n"
        )
        parsed = parse_resume_text(text)
        from app.db.models import ParseStatus, Resume, ResumeKind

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
        result = await run_matching(db, user)
        if result["count"] < 1:
            print(f"expected matches, got {result}", file=sys.stderr)
            return 1

        page = await list_matches(db, user, limit=10)
        if not page.items:
            print("no match items", file=sys.stderr)
            return 1
        top = page.items[0]
        if top.score <= 0 or top.score > 100:
            print(f"bad score {top.score}", file=sys.stderr)
            return 1
        if top.rationale is None:
            print("missing rationale", file=sys.stderr)
            return 1
    print("matching check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
