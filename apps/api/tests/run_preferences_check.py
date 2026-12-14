import asyncio
import sys
import uuid

from app.core.security import hash_password
from app.db.models import (
    Company,
    EmploymentType,
    Job,
    Match,
    ParseStatus,
    RemoteType,
    Resume,
    ResumeKind,
    Seniority,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.matching.scoring import score_job
from app.modules.matching.service import set_feedback
from app.modules.memory.preferences import (
    forget_preferences,
    get_learned_weights,
    get_preferences,
    is_learning_enabled,
    record_preference_signal,
    set_learning_enabled,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


def _job(title: str, company: Company, suffix: str) -> Job:
    return Job(
        company_id=company.id,
        title=title,
        description="Python FastAPI APIs.",
        apply_url="https://example.com/apply",
        canonical_url=f"https://example.com/jobs/{suffix}",
        content_hash=uuid.uuid4().hex,
        skills=["Python"],
        remote_type=RemoteType.remote,
        seniority=Seniority.senior,
        employment_type=EmploymentType.full_time,
        region="remote_global",
    )


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"prefs-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Prefs Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"prefs-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.flush()

        company = Company(name="Acme", domain=f"acme-{suffix}.example.com")
        db.add(company)
        await db.flush()
        job = _job("Senior Backend Engineer", company, suffix)
        job2 = _job("Backend Engineer", company, f"{suffix}-2")
        db.add_all([job, job2])
        await db.flush()

        profile = UserProfile(user_id=user.id, skills=["Python"], years_experience=6.0)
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
        db.add_all([profile, resume])
        await db.flush()
        match = Match(user_id=user.id, job_id=job.id, resume_id=resume.id, score=80.0)
        db.add(match)
        await db.commit()

        # Default: learning enabled, no weights yet.
        _check(await is_learning_enabled(db, str(user.id)), "learning must default on")
        _check(await get_learned_weights(db, str(user.id)) == {}, "no weights initially")
        _check(
            str((await get_preferences(db, other))["signal_count"]) == "0",
            "other user starts with no signals",
        )

        # Feedback records a signal and aggregates company weights.
        await set_feedback(db, user, str(match.id), "dismissed")
        prefs = await get_preferences(db, user)
        _check(prefs["signal_count"] == 1, f"expected 1 signal, got {prefs}")
        _check(prefs["signals"][0]["action"] == "dismissed", "signal action recorded")
        _check(prefs["weights"]["company"].get("acme") == -0.5, "dismissed company weight")
        _check(
            prefs["weights"]["skill"].get("python") == -0.5, "dismissed skill weight"
        )

        weights = await get_learned_weights(db, str(user.id))
        result = score_job(
            profile=profile,
            parsed={"skills": ["Python"]},
            resume_text="Python FastAPI",
            job=job2,
            preferences=weights or None,
            company_name="Acme",
        )
        _check(result["preference_adjustment"] < 0, "dismissed company lowers score")
        _check(result["rationale"]["learned_preferences"], "rationale cites learning")

        # Cross-user isolation: the other user learns nothing from this.
        _check(
            await get_learned_weights(db, str(other.id)) == {},
            "no cross-user preference learning",
        )

        # Disabling stops recording and applying, but keeps history.
        disabled = await set_learning_enabled(db, user, False)
        _check(disabled["enabled"] is False, "toggle off")
        _check(
            await record_preference_signal(db, user, job2, "saved", company_name="Acme")
            is None,
            "no signal recorded while disabled",
        )
        _check(
            (await get_preferences(db, user))["signal_count"] == 1,
            "history retained while disabled",
        )
        _check(
            await get_learned_weights(db, str(user.id)) == {},
            "weights not applied while disabled",
        )

        # Re-enabling resumes learning; saved partially offsets the dismissal.
        await set_learning_enabled(db, user, True)
        await record_preference_signal(db, user, job2, "saved", company_name="Acme")
        await db.commit()
        prefs = await get_preferences(db, user)
        _check(prefs["signal_count"] == 2, "second signal recorded after re-enable")
        # (-1.0 + 0.6) / (1.6 + 1) == -0.1538
        _check(
            prefs["weights"]["company"].get("acme") == -0.1538,
            f"saved offsets dismissal, got {prefs['weights']}",
        )

        # Forgetting clears signals and weights.
        await forget_preferences(db, user)
        prefs = await get_preferences(db, user)
        _check(prefs["signal_count"] == 0, "forget clears signal count")
        _check(prefs["weights"] == {}, "forget clears weights")
        _check(prefs["signals"] == [], "forget clears signal list")

    print("preferences check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
