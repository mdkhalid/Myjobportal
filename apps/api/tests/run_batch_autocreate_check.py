import asyncio
import sys
import uuid

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    Job,
    ParseStatus,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.batches.schemas import BatchCreateRequest, BatchOptions, BatchSelection
from app.modules.batches.service import create_batch, start_batch
from app.modules.portals.service import ensure_seed_adapters


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"autocreate-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="AutoCreate Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()
        await ensure_seed_adapters(db)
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
            title="Backend Engineer",
            description="Python APIs role.",
            apply_url=f"https://ashbyhq.com/apply/{suffix}",
            canonical_url=f"https://ashbyhq.com/apply/{suffix}",
            content_hash=f"autocreate-{suffix}",
            skills=["python"],
        )
        db.add(job)
        await db.commit()

        # Option OFF (default): no creation requirement even without consent.
        plain = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(mode="selected", job_ids=[str(job.id)]),
            ),
        )
        _check(plain.preflight is not None, "preflight must exist")
        assert plain.preflight is not None
        _check(
            plain.preflight.account_creations_required == [],
            f"option off must not require creations: {plain.preflight.account_creations_required}",
        )
        _check(
            "ashbyhq.com" in plain.preflight.portals,
            "ashbyhq domain must be listed as a portal",
        )

        # Option ON: Ashby supports create_account; flag is off by default
        # and consent is absent → creation required, and start fails closed.
        opted = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(mode="selected", job_ids=[str(job.id)]),
                options=BatchOptions(auto_create_accounts=True),
            ),
        )
        assert opted.preflight is not None
        _check(
            opted.preflight.account_creations_required == ["ashbyhq.com"],
            f"expected ashbyhq creation required, got {opted.preflight.account_creations_required}",
        )
        try:
            await start_batch(db, user, opted.id)
        except ApiError as exc:
            _check(
                exc.code == "ACCOUNT_CREATION_CONSENT_REQUIRED",
                f"unexpected error code {exc.code}",
            )
            _check(
                exc.details.get("account_creations_required") == ["ashbyhq.com"],
                f"error details must name the domain: {exc.details}",
            )
        else:
            _check(False, "start must fail closed when creation consent is missing")

    print("batch autocreate check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
