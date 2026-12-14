import asyncio
import sys
import uuid

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    EmploymentType,
    Job,
    Match,
    MatchStatus,
    ParseStatus,
    RemoteType,
    Resume,
    ResumeKind,
    Seniority,
    User,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.notifications.service import list_notifications
from app.modules.saved_searches.service import (
    create_saved_search,
    delete_saved_search,
    evaluate_all_saved_searches,
    evaluate_saved_search,
    list_saved_searches,
    update_saved_search,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


def _job(suffix: str, label: str, *, employment: EmploymentType) -> Job:
    return Job(
        title=f"Backend Engineer {label}",
        description="Python APIs",
        apply_url=f"https://example.com/apply/{suffix}-{label}",
        canonical_url=f"https://example.com/apply/{suffix}-{label}",
        content_hash=f"search-{suffix}-{label}",
        skills=["python"],
        remote_type=RemoteType.remote,
        seniority=Seniority.senior,
        employment_type=employment,
    )


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"search-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Search Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"search-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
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
            parsed_json={"skills": ["Python"]},
            version=1,
        )
        db.add(resume)
        await db.flush()

        jobs = {
            "hit": _job(suffix, "hit", employment=EmploymentType.full_time),
            "low": _job(suffix, "low", employment=EmploymentType.full_time),
            "dismissed": _job(suffix, "dismissed", employment=EmploymentType.full_time),
            "contract": _job(suffix, "contract", employment=EmploymentType.contract),
        }
        db.add_all(jobs.values())
        await db.flush()
        db.add_all(
            [
                Match(user_id=user.id, job_id=jobs["hit"].id, resume_id=resume.id, score=90.0),
                Match(user_id=user.id, job_id=jobs["low"].id, resume_id=resume.id, score=60.0),
                Match(
                    user_id=user.id,
                    job_id=jobs["dismissed"].id,
                    resume_id=resume.id,
                    score=95.0,
                    status=MatchStatus.dismissed,
                ),
                Match(user_id=user.id, job_id=jobs["contract"].id, resume_id=resume.id, score=88.0),
            ]
        )
        await db.commit()

        search = await create_saved_search(
            db,
            user,
            name="Remote full-time 70+",
            filters={"remote_type": "remote", "employment_type": "full_time"},
            min_score=70,
            alerts_enabled=True,
        )

        first = await evaluate_saved_search(db, user, search.id)
        _check(first.candidates == 1, f"expected 1 candidate, got {first}")
        _check(first.alerted == 1, f"expected 1 alert, got {first}")
        _check(first.job_ids == [str(jobs["hit"].id)], "alert must name the hit job")

        second = await evaluate_saved_search(db, user, search.id)
        _check(second.alerted == 0, f"re-evaluation must dedupe, got {second}")
        _check(second.candidates == 1, "candidate still counted after dedupe")

        notifications = await list_notifications(db, user, limit=20)
        hits = [n for n in notifications if n.type == "saved_search.match"]
        _check(len(hits) == 1, f"expected exactly 1 alert notification, got {len(hits)}")
        _check(hits[0].payload.get("job_id") == str(jobs["hit"].id), "payload carries job")

        # Disabled alerts preview candidates without consuming them.
        quiet = await create_saved_search(
            db, user, name="Quiet", filters={}, min_score=0, alerts_enabled=False
        )
        preview = await evaluate_saved_search(db, user, quiet.id)
        _check(preview.candidates == 3, f"disabled preview counts matches, got {preview}")
        _check(preview.alerted == 0, "disabled search must not alert")
        await update_saved_search(db, user, quiet.id, {"alerts_enabled": True})
        enabled = await evaluate_saved_search(db, user, quiet.id)
        _check(enabled.alerted == 3, f"enabling alerts the previewed jobs, got {enabled}")

        # Cross-user isolation.
        _check(
            await list_saved_searches(db, other) == [], "other user has no saved searches"
        )
        try:
            await evaluate_saved_search(db, other, search.id)
        except ApiError as exc:
            _check(exc.status_code == 404, f"expected 404 cross-user, got {exc.status_code}")
        else:
            _check(False, "cross-user evaluate must fail")

        # evaluate-all is scoped when a user_id is given (HTTP endpoint path).
        scoped = await evaluate_all_saved_searches(db, user_id=str(other.id))
        _check(scoped.searches_evaluated == 0, "scoped evaluate-all skips other users")

        await delete_saved_search(db, user, quiet.id)
        _check(
            len(await list_saved_searches(db, user)) == 1,
            "delete removes only the target search",
        )

    print("saved searches check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
