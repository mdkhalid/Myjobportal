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
from app.modules.career.service import get_skill_roadmap


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"roadmap-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Roadmap Tester",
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

        jobs = []
        for index in range(3):
            job = Job(
                title=f"Backend Engineer {index} {suffix}",
                description="Python APIs role.",
                apply_url=f"https://example.com/apply/{suffix}-{index}",
                canonical_url=f"https://example.com/apply/{suffix}-{index}",
                content_hash=f"roadmap-{suffix}-{index}",
                skills=["python"],
            )
            jobs.append(job)
        db.add_all(jobs)
        await db.flush()
        db.add_all(
            [
                Match(
                    user_id=user.id, job_id=jobs[0].id, resume_id=resume.id,
                    score=90, status=MatchStatus.new,
                    missing_skills=["kubernetes", "kafka"],
                ),
                Match(
                    user_id=user.id, job_id=jobs[1].id, resume_id=resume.id,
                    score=85, status=MatchStatus.saved,
                    missing_skills=["kubernetes"],
                ),
                Match(
                    user_id=user.id, job_id=jobs[2].id, resume_id=resume.id,
                    score=99, status=MatchStatus.dismissed,
                    missing_skills=["rust"],
                ),
            ]
        )
        await db.commit()

        roadmap = await get_skill_roadmap(db, user)
        skills = [item.skill for item in roadmap.items]
        _check(skills == ["kubernetes", "kafka"], f"unexpected roadmap skills: {skills}")
        _check("rust" not in skills, "dismissed match skills must be excluded")
        _check(
            roadmap.matches_considered == 2,
            f"must consider 2 non-dismissed matches, got {roadmap.matches_considered}",
        )
        _check(roadmap.items[0].share > roadmap.items[1].share, "shares must descend")

    print("roadmap check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
