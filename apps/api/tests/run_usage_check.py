import asyncio
import sys
import uuid

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    Application,
    AppMethod,
    AppStatus,
    Batch,
    BatchStatus,
    Generation,
    GenStatus,
    GenType,
    Job,
    Resume,
    User,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.usage.service import (
    delete_override,
    enforce_application_quota,
    enforce_daily_batch_cap,
    enforce_generation_quota,
    get_admin_usage,
    get_user_usage,
    resolve_limits,
    upsert_override,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        admin = User(
            email=f"usage-admin-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Usage Admin",
            role=UserRole.admin,
            status=UserStatus.active,
        )
        user = User(
            email=f"usage-user-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Usage User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([admin, user])
        await db.commit()

        # Non-admins cannot read the admin-wide dashboard.
        try:
            await get_admin_usage(db, user)
        except ApiError as exc:
            _check(
                exc.status_code == 403 and exc.code == "FORBIDDEN",
                f"expected 403 FORBIDDEN, got {exc.status_code} {exc.code}",
            )
        else:
            _check(False, "non-admin admin usage must be forbidden")

        admin_usage = await get_admin_usage(db, admin)
        _check(admin_usage.users >= 2, "admin usage should count users")
        _check("monthly_budget_usd" in admin_usage.budget, "budget block present")
        _check(len(admin_usage.daily) == 14, "admin daily series has 14 points")

        me = await get_user_usage(db, user)
        _check(
            me.quotas["monthly_generation_limit"].limit == 200,
            "default generation limit should be 200",
        )

        # Admin sets overrides; they resolve for the target user.
        override = await upsert_override(
            db,
            admin,
            str(user.id),
            {"monthly_generation_limit": 1, "daily_batch_limit": 1},
        )
        _check(override.overrides.get("monthly_generation_limit") == 1, "override persisted")
        limits = await resolve_limits(db, str(user.id))
        _check(
            limits["monthly_generation_limit"] == 1 and limits["daily_batch_limit"] == 1,
            "resolved limits should reflect the override",
        )

        # Unknown keys and invalid values are rejected without writing.
        try:
            await upsert_override(db, admin, str(user.id), {"not_a_key": 5})
        except ApiError as exc:
            _check(exc.status_code == 422, f"unknown key should be 422, got {exc.status_code}")
        else:
            _check(False, "unknown override key must be rejected")

        try:
            await upsert_override(db, admin, str(user.id), {"monthly_generation_limit": 0})
        except ApiError as exc:
            _check(exc.status_code == 422, f"zero value should be 422, got {exc.status_code}")
        else:
            _check(False, "zero override value must be rejected")

        # Seed a job + resume + one succeeded generation.
        job = Job(
            title="Usage Test Job",
            description="A job for quota checks.",
            apply_url="https://example.com/apply",
            canonical_url=f"https://example.com/jobs/{suffix}",
            content_hash=f"job-hash-{suffix}",
        )
        resume = Resume(
            user_id=str(user.id),
            file_key=f"users/{user.id}/resume-{suffix}.pdf",
            file_mime="application/pdf",
            file_size=2048,
            content_hash=f"resume-hash-{suffix}",
        )
        db.add_all([job, resume])
        await db.flush()

        generation = Generation(
            user_id=str(user.id),
            job_id=str(job.id),
            resume_id=str(resume.id),
            type=GenType.tailored_resume,
            status=GenStatus.succeeded,
            prompt_version="p",
            idempotency_key=f"usage-gen-{suffix}",
        )
        db.add(generation)
        await db.commit()

        # Generation quota: limit 1, used 1 -> 402 on the next new generation.
        try:
            await enforce_generation_quota(db, user)
        except ApiError as exc:
            _check(
                exc.status_code == 402 and exc.code == "QUOTA_EXCEEDED",
                f"expected 402 QUOTA_EXCEEDED, got {exc.status_code} {exc.code}",
            )
            _check(
                exc.details.get("metric") == "monthly_generation_limit",
                "details should name the exceeded metric",
            )
        else:
            _check(False, "generation quota must block once at limit")

        # Daily batch cap: no batch yet today -> passes; after one batch -> 402.
        await enforce_daily_batch_cap(db, user)
        batch = Batch(user_id=str(user.id), status=BatchStatus.draft)
        db.add(batch)
        await db.commit()
        try:
            await enforce_daily_batch_cap(db, user)
        except ApiError as exc:
            _check(
                exc.status_code == 402
                and exc.details.get("metric") == "daily_batch_limit",
                f"batch cap should 402 daily_batch_limit, got {exc.status_code}",
            )
        else:
            _check(False, "daily batch cap must block once at limit")

        # Application monthly quota: override to 1, seed one application, block the next.
        await upsert_override(
            db,
            admin,
            str(user.id),
            {
                "monthly_generation_limit": 1,
                "daily_batch_limit": 1,
                "monthly_application_limit": 1,
            },
        )
        await enforce_application_quota(db, user)
        application = Application(
            user_id=str(user.id),
            job_id=str(job.id),
            status=AppStatus.submitted,
            method=AppMethod.manual,
        )
        db.add(application)
        await db.commit()
        try:
            await enforce_application_quota(db, user)
        except ApiError as exc:
            _check(
                exc.status_code == 402
                and exc.details.get("metric") == "monthly_application_limit",
                f"application quota should 402, got {exc.status_code}",
            )
        else:
            _check(False, "application quota must block once at limit")

        # Explicit null means unlimited for that key.
        await upsert_override(
            db,
            admin,
            str(user.id),
            {
                "monthly_generation_limit": None,
                "daily_batch_limit": 1,
                "monthly_application_limit": 1,
            },
        )
        unlimited = await resolve_limits(db, str(user.id))
        _check(
            unlimited["monthly_generation_limit"] is None,
            "null override value should mean unlimited",
        )
        await enforce_generation_quota(db, user)  # must not raise

        # Clearing the override row falls back to global defaults.
        await delete_override(db, admin, str(user.id))
        defaults = await resolve_limits(db, str(user.id))
        _check(
            defaults["monthly_generation_limit"] == 200
            and defaults["daily_batch_limit"] == 50,
            "cleared override should fall back to defaults",
        )

        admin_after = await get_admin_usage(db, admin)
        _check(
            all(o.user_id != str(user.id) for o in admin_after.overrides),
            "cleared override should disappear from the admin list",
        )

    print("usage check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
