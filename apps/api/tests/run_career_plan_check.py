import asyncio
import sys
import uuid

from app.core.security import hash_password
from app.db.models import (
    Job,
    Match,
    MatchStatus,
    ParseStatus,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.career.agent import get_career_plan


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"plan-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Plan Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()
        resume = Resume(
            user_id=user.id,
            kind=ResumeKind.master,
            title="cv.pdf",
            file_key=f"users/{user.id}/resumes/test/cv.pdf",
            file_mime="application/pdf",
            file_size=100,
            content_hash=uuid.uuid4().hex,
            parse_status=ParseStatus.parsed,
            parsed_json={"skills": ["python"]},
            version=1,
        )
        db.add(resume)
        await db.flush()
        db.add(UserProfile(user_id=user.id, skills=["python"]))
        job = Job(
            title=f"Backend Engineer {suffix}",
            description="Python APIs role.",
            apply_url=f"https://example.com/apply/{suffix}-plan",
            canonical_url=f"https://example.com/apply/{suffix}-plan",
            content_hash=f"plan-{suffix}",
            salary_min=120,
            salary_max=140,
            salary_currency="USD",
            skills=["python"],
        )
        db.add(job)
        await db.flush()
        db.add(
            Match(
                user_id=user.id, job_id=job.id, resume_id=resume.id,
                score=90, status=MatchStatus.new, missing_skills=["kubernetes"],
            )
        )
        await db.commit()

        plan = await get_career_plan(db, user)
        _check(len(plan.days) == 7, f"plan must have 7 days, got {len(plan.days)}")
        titles = " ".join(day.title for day in plan.days)
        _check("kubernetes" in titles, "plan must reference the roadmap gap")
        _check("Backend Engineer" in titles, "plan must reference the top match")

    print("career plan check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
