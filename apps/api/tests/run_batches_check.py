import asyncio
import sys
import uuid

import app.modules.batches.service as batch_service
from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    Application,
    Job,
    JobStatus,
    Match,
    MatchStatus,
    ParseStatus,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserQuotaOverride,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.batches.schemas import BatchCreateRequest, BatchSelection
from app.modules.batches.service import (
    cancel_batch,
    create_batch,
    get_batch,
    retry_failed_items,
    retry_item,
    start_batch,
)
from app.modules.portals.service import ensure_seed_adapters, record_consent
from app.modules.resumes.parser import parse_resume_text


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


def _job(suffix: str, label: str, status: JobStatus = JobStatus.active) -> Job:
    return Job(
        title=f"Backend Engineer {label} {suffix}",
        description="Build APIs with Python and FastAPI. PostgreSQL experience required.",
        apply_url=f"https://example.com/apply/{suffix}-{label}",
        canonical_url=f"https://example.com/apply/{suffix}-{label}",
        content_hash=f"{suffix}-{label}",
        status=status,
        skills=["python", "fastapi"],
    )


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    email = f"batch-{suffix}@example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Batch Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"batch-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.flush()

        parsed = parse_resume_text(
            "Batch Tester\n"
            f"{email}\n"
            "Senior Backend Engineer with Python FastAPI PostgreSQL experience.\n"
            "Built APIs with FastAPI and PostgreSQL for six years.\n"
        )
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
        jobs = {
            label: _job(
                suffix, label, JobStatus.expired if label == "expired" else JobStatus.active
            )
            for label in ("ok1", "ok2", "expired", "dismissed", "applied")
        }
        jobs["ok1"].apply_url = f"https://www.greenhouse.io/jobs/{suffix}-ok1/apply"
        db.add_all(jobs.values())
        db.add(UserProfile(user_id=user.id, skills=parsed.get("skills") or []))
        adapters = await ensure_seed_adapters(db)
        greenhouse = next(a for a in adapters if a.domain == "greenhouse.io")
        await db.flush()

        db.add_all(
            [
                Match(
                    user_id=user.id,
                    job_id=jobs["dismissed"].id,
                    resume_id=resume.id,
                    score=90,
                    status=MatchStatus.dismissed,
                    missing_skills=[],
                ),
                Match(
                    user_id=user.id,
                    job_id=jobs["applied"].id,
                    resume_id=resume.id,
                    score=95,
                    status=MatchStatus.applied,
                    missing_skills=[],
                ),
                Match(
                    user_id=user.id,
                    job_id=jobs["ok2"].id,
                    resume_id=resume.id,
                    score=88,
                    status=MatchStatus.new,
                    missing_skills=["kafka"],
                ),
                Application(user_id=user.id, job_id=jobs["applied"].id, resume_id=resume.id),
            ]
        )
        await db.commit()

        # Preflight: expired/applied/dismissed/duplicate reported, order kept.
        selection = BatchSelection(
            mode="selected",
            job_ids=[
                str(jobs["ok1"].id),
                str(jobs["ok1"].id),
                str(jobs["expired"].id),
                str(jobs["applied"].id),
                str(jobs["dismissed"].id),
                str(jobs["ok2"].id),
            ],
        )
        created = await create_batch(
            db, user, BatchCreateRequest(resume_id=str(resume.id), selection=selection)
        )
        _check(created.status == "draft", f"batch must start as draft, got {created.status}")
        preflight = created.preflight
        _check(preflight is not None, "create must return preflight")
        assert preflight is not None
        _check(
            preflight.accepted == [str(jobs["ok1"].id), str(jobs["ok2"].id)],
            f"unexpected accepted: {preflight.accepted}",
        )
        quota = preflight.quota
        _check(quota is not None, "preflight must include quota readout")
        assert quota is not None
        _check(quota.accepted == 2 and quota.sufficient, f"unexpected quota readout: {quota}")
        _check(
            {
                "monthly_generation_limit",
                "monthly_application_limit",
                "daily_batch_limit",
            }
            <= set(quota.quotas),
            f"quota metrics missing: {list(quota.quotas)}",
        )
        _check(
            preflight.portals == ["example.com", "greenhouse.io"],
            f"unexpected portals: {preflight.portals}",
        )
        _check(
            preflight.consents_required == ["greenhouse.io"],
            f"expected greenhouse consent required, got {preflight.consents_required}",
        )
        fetched = await get_batch(db, user, created.id)
        _check(
            fetched.preflight is not None
            and fetched.preflight.quota is not None
            and fetched.preflight.quota.accepted == 2,
            "preflight quota readout must persist on the batch snapshot",
        )
        _check(
            fetched.preflight.portals == ["example.com", "greenhouse.io"]
            and fetched.preflight.consents_required == ["greenhouse.io"],
            "preflight portal/consent readout must persist on the batch snapshot",
        )

        # Recording only one required consent still flags the portal; both clears it.
        await record_consent(
            db,
            user,
            scope="portal_account",
            version="2026-01",
            granted=True,
            adapter_id=str(greenhouse.id),
        )
        partial = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(mode="selected", job_ids=[str(jobs["ok1"].id)]),
            ),
        )
        _check(
            partial.preflight is not None
            and partial.preflight.portals == ["greenhouse.io"]
            and partial.preflight.consents_required == ["greenhouse.io"],
            f"auto_apply consent should still be required: {partial.preflight}",
        )
        await cancel_batch(db, user, partial.id)

        await record_consent(
            db,
            user,
            scope="auto_apply",
            version="2026-01",
            granted=True,
            adapter_id=str(greenhouse.id),
        )
        cleared = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(mode="selected", job_ids=[str(jobs["ok1"].id)]),
            ),
        )
        _check(
            cleared.preflight is not None
            and cleared.preflight.consents_required == [],
            f"consents should be satisfied: {cleared.preflight}",
        )
        await cancel_batch(db, user, cleared.id)
        reasons = {e.job_id: e.reason for e in preflight.exclusions}
        _check(reasons[str(jobs["expired"].id)] == "job_expired", f"reasons: {reasons}")
        _check(reasons[str(jobs["applied"].id)] == "already_applied", f"reasons: {reasons}")
        _check(reasons[str(jobs["dismissed"].id)] == "dismissed", f"reasons: {reasons}")
        _check(reasons[str(jobs["ok1"].id)] == "duplicate", f"reasons: {reasons}")

        # Cross-user batch access is 404.
        try:
            await get_batch(db, other, created.id)
        except ApiError as exc:
            _check(exc.status_code == 404, f"expected 404, got {exc.status_code}")
        else:
            _check(False, "cross-user get_batch must fail")

        # Force ok2 generation to fail; ok1 must still succeed (isolation).
        original = batch_service.request_generation

        async def flaky(
            db_, user_, *, job_id, resume_id, gen_type="tailored_resume", style="classic"
        ):
            if job_id == str(jobs["ok2"].id):
                raise RuntimeError("boom: generator unavailable")
            return await original(
                db_, user_, job_id=job_id, resume_id=resume_id, gen_type=gen_type, style=style
            )

        batch_service.request_generation = flaky  # type: ignore[misc]
        try:
            started = await start_batch(db, user, created.id)
        finally:
            batch_service.request_generation = original  # type: ignore[misc]

        _check(started.status == "completed", f"batch must complete, got {started.status}")
        by_job = {item.job_id: item for item in started.items}
        _check(
            by_job[str(jobs["ok1"].id)].stage == "generated",
            f"ok1 must generate: {by_job[str(jobs['ok1'].id)]}",
        )
        _check(
            by_job[str(jobs["ok1"].id)].generation_id is not None,
            "generated item must link its generation",
        )
        failed_item = by_job[str(jobs["ok2"].id)]
        _check(failed_item.stage == "failed", f"ok2 must fail in isolation: {failed_item}")
        _check(
            failed_item.error is not None and "boom" in failed_item.error,
            f"failed item must carry the error: {failed_item.error}",
        )
        _check(
            started.succeeded == 1 and started.failed == 1,
            f"counters wrong: succeeded={started.succeeded} failed={started.failed}",
        )

        # Retry only the failed item; it now succeeds with the real generator.
        retried = await retry_item(db, user, created.id, failed_item.id)
        _check(retried.succeeded == 2 and retried.failed == 0, "retry must heal the batch")
        retried_item = next(i for i in retried.items if i.id == failed_item.id)
        _check(retried_item.attempts == 2, f"attempts must increment: {retried_item.attempts}")

        # Incremental rerun: a second batch with both jobs failing is healed by
        # retry_failed_items, which touches only failed items.
        second = await create_batch(
            db, user, BatchCreateRequest(resume_id=str(resume.id), selection=selection)
        )

        async def always_fails(
            db_, user_, *, job_id, resume_id, gen_type="tailored_resume", style="classic"
        ):
            raise RuntimeError("boom: generator unavailable for both")

        batch_service.request_generation = always_fails  # type: ignore[misc]
        try:
            failed_batch = await start_batch(db, user, second.id)
        finally:
            batch_service.request_generation = original  # type: ignore[misc]
        _check(
            failed_batch.succeeded == 0 and failed_batch.failed == 2,
            f"both items must fail in isolation: {failed_batch}",
        )

        healed = await retry_failed_items(db, user, second.id)
        _check(
            healed.succeeded == 2 and healed.failed == 0,
            f"bulk retry must heal the batch: {healed}",
        )
        _check(
            all(i.stage == "generated" for i in healed.items),
            "incremental rerun must leave every item generated",
        )
        # A further bulk retry with no failures is a no-op.
        noop = await retry_failed_items(db, user, second.id)
        _check(noop.status == "completed" and noop.failed == 0, "no-op retry must stay completed")

        # All-mode resolves from matches server-side, excluding dismissed/applied.
        all_created = await create_batch(
            db,
            user,
            BatchCreateRequest(resume_id=str(resume.id), selection=BatchSelection(mode="all")),
        )
        all_preflight = all_created.preflight
        assert all_preflight is not None
        _check(
            str(jobs["ok2"].id) in all_preflight.accepted,
            "all-mode must include the new ok2 match",
        )
        _check(
            str(jobs["dismissed"].id) not in all_preflight.accepted
            and str(jobs["applied"].id) not in all_preflight.accepted,
            "all-mode must exclude dismissed/applied",
        )

        # Cancel a draft batch: queued items are cancelled, never run.
        cancelled = await cancel_batch(db, user, all_created.id)
        _check(cancelled.status == "cancelled", "cancelled batch must report cancelled")
        _check(
            all(i.stage == "cancelled" for i in cancelled.items[:1]) if cancelled.items else True,
            "queued items must be cancelled",
        )

        # Starting a cancelled batch is a state error.
        try:
            await start_batch(db, user, all_created.id)
        except ApiError as exc:
            _check(exc.status_code == 409, f"expected 409, got {exc.status_code}")
        else:
            _check(False, "starting a cancelled batch must fail")

        # Preflight quota readout blocks when remaining quota cannot cover the batch.
        override = await db.get(UserQuotaOverride, user.id)
        if override is None:
            override = UserQuotaOverride(user_id=user.id, overrides={})
            db.add(override)
        override.overrides = {"monthly_generation_limit": 2}
        await db.commit()
        try:
            await create_batch(
                db,
                user,
                BatchCreateRequest(
                    resume_id=str(resume.id),
                    selection=BatchSelection(mode="selected", job_ids=[str(jobs["ok1"].id)]),
                ),
            )
        except ApiError as exc:
            _check(
                exc.status_code == 402 and exc.code == "QUOTA_EXCEEDED",
                f"expected 402 QUOTA_EXCEEDED, got {exc.status_code} {exc.code}",
            )
            _check("shortfalls" in exc.details, "quota error must expose shortfalls")
        else:
            _check(False, "preflight must block when generation quota is insufficient")

        refreshed_override = await db.get(UserQuotaOverride, user.id)
        assert refreshed_override is not None
        refreshed_override.overrides = {"monthly_generation_limit": 3}
        await db.commit()
        allowed = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(mode="selected", job_ids=[str(jobs["ok1"].id)]),
            ),
        )
        allowed_quota = allowed.preflight.quota if allowed.preflight is not None else None
        _check(allowed_quota is not None, "preflight quota readout missing")
        assert allowed_quota is not None
        gen_metric = allowed_quota.quotas["monthly_generation_limit"]
        _check(
            gen_metric.limit == 3 and gen_metric.used == 2 and gen_metric.remaining == 1,
            f"unexpected generation metric: {gen_metric}",
        )
        _check(allowed_quota.sufficient, "quota must be sufficient with one remaining")
        await cancel_batch(db, user, allowed.id)

    print("batches check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
