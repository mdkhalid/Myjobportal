import asyncio
import sys
import uuid

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    Application,
    AppMethod,
    AppStatus,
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
from app.modules.agent.apply_service import get_attempt, handoff, start_apply
from app.modules.batches.schemas import BatchCreateRequest, BatchSelection
from app.modules.batches.service import create_batch, start_batch
from app.modules.memory.service import (
    get_reusable_answer,
    sync_from_parsed_resume,
)
from app.modules.portals.service import ensure_seed_adapters
from app.modules.resumes.parser import parse_resume_text


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


def _job(suffix: str, label: str, domain: str) -> Job:
    return Job(
        title=f"Backend Engineer {label} {suffix}",
        description="Build APIs with Python and FastAPI. PostgreSQL required.",
        apply_url=f"https://{domain}/apply/{suffix}-{label}",
        canonical_url=f"https://{domain}/apply/{suffix}-{label}",
        content_hash=f"apply-{suffix}-{label}",
        skills=["python", "fastapi"],
    )


async def main() -> int:
    get_settings().feature_auto_apply = True
    suffix = uuid.uuid4().hex[:8]
    email = f"apply-{suffix}@example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Apply Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"apply-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.flush()
        await ensure_seed_adapters(db)

        parsed = parse_resume_text(
            "Apply Tester\n"
            f"{email}\n"
            "Backend Engineer with Python FastAPI experience.\n"
            "Built APIs with FastAPI and PostgreSQL for six years.\n"
        )
        # Parser leaves phone/location empty: dry run must hand off for phone.
        parsed["contact"]["location"] = "Bengaluru"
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
        jobs = {
            "greenhouse": _job(suffix, "gh", "www.greenhouse.io"),
            "evil": _job(suffix, "evil", "evil.example.com"),
            "applied": _job(suffix, "done", "greenhouse.io"),
        }
        db.add_all(jobs.values())
        await db.commit()

        # Confirm parsed facts so they may be used for filling.
        from app.db.models import MemorySource

        await sync_from_parsed_resume(
            db, str(user.id), parsed, source=MemorySource.user_edit, confirm=True
        )
        await db.commit()

        batch = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(
                    mode="selected",
                    job_ids=[
                        str(jobs["greenhouse"].id),
                        str(jobs["evil"].id),
                        str(jobs["applied"].id),
                    ],
                ),
            ),
        )
        started = await start_batch(db, user, batch.id)
        _check(started.succeeded == 3, f"expected 3 generated, got {started.succeeded}")
        items = {item.job_id: item for item in started.items}

        # Non-allowlisted portal: checklist blocks, attempt failed, nothing filled.
        evil = await start_apply(
            db, user, batch_id=batch.id, item_id=items[str(jobs["evil"].id)].id, dry_run=True
        )
        _check(evil.stage == "failed", f"evil domain must fail checklist, got {evil.stage}")
        _check(
            "portal_not_allowlisted" in (evil.error or ""),
            f"evil attempt error must name the block: {evil.error}",
        )

        # Already-submitted application blocks with skipped item.
        db.add(
            Application(
                user_id=user.id,
                job_id=jobs["applied"].id,
                resume_id=resume.id,
                status=AppStatus.submitted,
                method=AppMethod.auto,
            )
        )
        await db.commit()
        blocked = await start_apply(
            db, user, batch_id=batch.id, item_id=items[str(jobs["applied"].id)].id, dry_run=True
        )
        _check(blocked.stage == "failed", "already-applied must block")
        _check("already_applied" in (blocked.error or ""), "block must name already_applied")

        # Dry run on allowlisted portal: missing phone -> awaiting_user handoff.
        gh_item = items[str(jobs["greenhouse"].id)]
        attempt = await start_apply(db, user, batch_id=batch.id, item_id=gh_item.id, dry_run=True)
        _check(attempt.stage == "awaiting_user", f"expected handoff, got {attempt.stage}")
        fields = attempt.evidence.get("fields", {})
        _check(fields["email"]["source"] == "fact:contact.email", f"email provenance: {fields}")
        _check("phone" in attempt.evidence.get("unknown_fields", []), "phone must be unknown")

        # Sensitive handoff values are refused outright.
        try:
            await handoff(
                db,
                user,
                batch_id=batch.id,
                item_id=gh_item.id,
                answers={"otp_code": "123456"},
            )
        except ApiError as exc:
            _check(exc.status_code == 422, f"expected 422 for OTP, got {exc.status_code}")
        else:
            _check(False, "OTP handoff must be refused")

        # User supplies the phone number and consents to reuse.
        done = await handoff(
            db,
            user,
            batch_id=batch.id,
            item_id=gh_item.id,
            answers={"phone": "+91 9000000000"},
            consent_to_reuse_answers=True,
        )
        _check(done.stage == "filling", f"dry run must complete filling, got {done.stage}")
        _check(done.evidence.get("dry_run_complete") is True, "dry_run_complete must be set")
        _check(done.evidence.get("submitted") is False, "dry run must never submit")
        done_fields = done.evidence.get("fields", {})
        _check(done_fields["phone"]["source"] == "handoff", "phone source must be handoff")

        # The consented answer is now reusable from the answer bank.
        reused = await get_reusable_answer(db, str(user.id), "What is your phone number?")
        _check(reused is not None, "handoff answer must be reusable with consent")
        await db.commit()

        # Idempotency: re-starting reuses the same attempt row.
        again = await start_apply(db, user, batch_id=batch.id, item_id=gh_item.id, dry_run=True)
        _check(again.id == attempt.id, "attempt must be idempotent per (user, job, version)")

        # Real (non-dry-run) without auto_apply consent blocks at checklist.
        real = await start_apply(db, user, batch_id=batch.id, item_id=gh_item.id, dry_run=False)
        _check(real.stage == "failed", "real run without consent must block")
        _check(
            "auto_apply_consent_required" in (real.error or ""),
            f"block must name consent: {real.error}",
        )

        # Cross-user attempt access is 404.
        try:
            await get_attempt(db, other, attempt.id)
        except ApiError as exc:
            _check(exc.status_code == 404, f"expected 404, got {exc.status_code}")
        else:
            _check(False, "cross-user get_attempt must fail")

    print("apply check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
