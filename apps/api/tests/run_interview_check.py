import asyncio
import sys
import uuid

from app.core.security import hash_password
from app.db.models import Job, MemorySource, User, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.career.interview import get_interview_prep
from app.modules.memory.service import sync_from_parsed_resume


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"prep-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Prep Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()
        parsed = {
            "contact": {"name": "Prep Tester", "email": user.email},
            "summary": "Backend engineer with Python FastAPI PostgreSQL experience.",
            "skills": ["python", "fastapi"],
            "experience": [
                {
                    "company": "Acme",
                    "title": "Backend Engineer",
                    "start": "2020-01",
                    "end": "2023-06",
                    "bullets": ["Built FastAPI services handling 3 production APIs"],
                    "technologies": ["fastapi"],
                }
            ],
            "education": [],
            "projects": [],
            "certifications": [],
            "languages": [],
            "confidence": {"overall": 0.9, "experience": 0.9, "skills": 0.9},
        }
        await sync_from_parsed_resume(
            db, str(user.id), parsed, source=MemorySource.user_edit, confirm=True
        )
        job = Job(
            title="Senior Backend Engineer",
            description="Python FastAPI PostgreSQL Kubernetes role building APIs.",
            apply_url=f"https://example.com/apply/{suffix}-prep",
            canonical_url=f"https://example.com/apply/{suffix}-prep",
            content_hash=f"prep-{suffix}",
            skills=["python", "fastapi", "kubernetes"],
        )
        db.add(job)
        await db.commit()

        prep = await get_interview_prep(db, user, job_id=str(job.id))
        kinds = [item.kind for item in prep.questions]
        _check("technical" in kinds, f"expected technical questions: {kinds}")
        _check("gap" in kinds, f"expected gap question for kubernetes: {kinds}")
        _check(prep.questions[-1].kind == "closing", "last question must be closing")
        gap = next(item for item in prep.questions if item.kind == "gap")
        _check(gap.skill == "kubernetes", "gap skill must be kubernetes")

    print("interview check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
