from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import Job, JobSource, JobStatus, PreferenceSignal, User, UserRole
from app.db.session import async_session_factory
from app.modules.admin.service import (
    create_source,
    delete_source,
    get_feedback_summary,
    get_source,
    list_audit_logs,
    list_sources,
    patch_source,
)
from app.modules.ingestion.config import normalize_source_config


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


async def main() -> None:
    async with async_session_factory() as db:
        suf = uuid.uuid4().hex[:8]
        admin = User(
            email=f"srcadmin-{suf}@example.com",
            password_hash="x",
            full_name="Admin",
            role=UserRole.admin,
        )
        user = User(email=f"srcuser-{suf}@example.com", password_hash="x", full_name="User")
        source = JobSource(name=f"remotive-{suf}", type="api", config={}, enabled=True)
        db.add_all([admin, user, source])
        await db.commit()
        await db.refresh(admin)
        await db.refresh(user)
        await db.refresh(source)

        now = datetime.now(timezone.utc)
        job = Job(
            source_id=source.id,
            title="Backend Engineer",
            description="desc",
            apply_url=f"https://example.com/jobs/{suf}/apply",
            canonical_url=f"https://example.com/jobs/{suf}",
            content_hash=f"h1-{suf}",
            status=JobStatus.active,
        )
        expired_job = Job(
            source_id=source.id,
            title="Expired Job",
            description="desc",
            apply_url=f"https://example.com/jobs/{suf}-expired/apply",
            canonical_url=f"https://example.com/jobs/{suf}-expired",
            content_hash=f"h2-{suf}",
            status=JobStatus.expired,
            first_seen_at=now - timedelta(hours=48),
        )
        archived_job = Job(
            source_id=source.id,
            title="Archived Job",
            description="desc",
            apply_url=f"https://example.com/jobs/{suf}-archived/apply",
            canonical_url=f"https://example.com/jobs/{suf}-archived",
            content_hash=f"h3-{suf}",
            status=JobStatus.archived,
            first_seen_at=now - timedelta(days=10),
        )
        db.add_all([job, expired_job, archived_job])
        await db.flush()
        db.add_all(
            [
                PreferenceSignal(
                    user_id=user.id,
                    job_id=job.id,
                    action="saved",
                    weight=0.6,
                    features={"company": "Acme"},
                ),
                PreferenceSignal(
                    user_id=user.id,
                    job_id=job.id,
                    action="dismissed",
                    weight=-1.0,
                    features={"company": "Globex"},
                ),
                PreferenceSignal(
                    user_id=user.id,
                    job_id=job.id,
                    action="applied",
                    weight=1.0,
                    features={"company": f"Initech-{suf}", "title": "Backend Engineer"},
                    created_at=now + timedelta(seconds=30),
                ),
            ]
        )
        await db.commit()

        sources = await list_sources(db, admin)
        row = next(s for s in sources if s.id == str(source.id))
        _check(row.enabled is True, "seeded source must be enabled")
        _check(row.health == "never_synced", f"unexpected initial health: {row.health}")
        _check(row.config == {}, "empty config expected")
        _check(row.job_count == 3, f"expected 3 jobs, got {row.job_count}")
        _check(row.active_job_count == 1, f"expected 1 active job, got {row.active_job_count}")
        _check(
            row.expired_job_count == 1 and row.archived_job_count == 1,
            "expired/archived metrics must be reported",
        )
        _check(row.jobs_last_24h == 1, f"expected 1 job in 24h, got {row.jobs_last_24h}")
        _check(row.jobs_last_7d == 2, f"expected 2 jobs in 7d, got {row.jobs_last_7d}")

        # Health transitions: ok after a clean sync, error on last_error, disabled wins.
        source.last_synced_at = now
        await db.commit()
        _check(
            (await get_source(db, admin, str(source.id))).health == "ok",
            "health should be ok",
        )
        source.last_error = "upstream 500"
        await db.commit()
        _check(
            (await get_source(db, admin, str(source.id))).health == "error",
            "health should be error with last_error",
        )
        source.last_error = None
        await db.commit()

        # Config validation boundaries.
        for bad in (
            {"unknown": 1},
            {"rate_limit_per_minute": 0},
            {"rate_limit_per_minute": True},
            {"max_items_per_sync": 501},
            {"mapping": {"nope": "field"}},
            {"mapping": {"title": ""}},
            {"mapping": "title"},
        ):
            try:
                normalize_source_config(bad)
            except ApiError as exc:
                _check(exc.status_code == 422, f"expected 422 for {bad}, got {exc.status_code}")
            else:
                raise AssertionError(f"invalid config accepted: {bad}")

        clean_config = normalize_source_config(
            {
                "rate_limit_per_minute": 30,
                "max_items_per_sync": 50,
                "request_timeout_seconds": 20,
                "mapping": {"title": "position", "apply_url": "url"},
            }
        )
        patched = await patch_source(
            db, admin, str(source.id), enabled=False, config=clean_config, ip="127.0.0.1"
        )
        _check(patched.enabled is False, "source must be disabled")
        _check(patched.health == "disabled", f"disabled health expected, got {patched.health}")
        _check(patched.config["rate_limit_per_minute"] == 30, "rate limit config not stored")
        _check(patched.config["mapping"]["title"] == "position", "mapping config not stored")

        # Full CRUD: create, get, rename/type patch, duplicate guards, delete.
        created = await create_source(
            db,
            admin,
            name=f"Custom-{suf}",
            type="rss",
            enabled=True,
            config={"max_items_per_sync": 10, "mapping": {"title": "headline"}},
            ip="127.0.0.1",
        )
        _check(created.name == f"custom-{suf}", f"name should normalize: {created.name}")
        _check(created.type == "rss", "type not stored")
        _check(created.config["max_items_per_sync"] == 10, "created config missing")
        _check(created.health == "never_synced", "new source starts never_synced")

        try:
            await create_source(db, admin, name=f"custom-{suf}")
        except ApiError as exc:
            _check(exc.status_code == 409 and exc.code == "SOURCE_EXISTS", "duplicate must be 409")
        else:
            raise AssertionError("duplicate source name must be rejected")

        for bad_name in ("", "Bad Name", "x" * 65):
            try:
                await create_source(db, admin, name=bad_name)
            except ApiError as exc:
                _check(exc.status_code == 422, f"expected 422 for name {bad_name!r}")
            else:
                raise AssertionError(f"invalid source name accepted: {bad_name!r}")

        try:
            await create_source(db, admin, name=f"badtype-{suf}", type="ftp")
        except ApiError as exc:
            _check(exc.status_code == 422, "invalid source type must be 422")
        else:
            raise AssertionError("invalid source type must be rejected")

        try:
            await create_source(
                db, admin, name=f"badcfg-{suf}", config={"rate_limit_per_minute": 0}
            )
        except ApiError as exc:
            _check(exc.status_code == 422, "invalid source config must be 422")
        else:
            raise AssertionError("invalid source config must be rejected")

        try:
            await patch_source(db, admin, str(created.id), name=f"remotive-{suf}")
        except ApiError as exc:
            _check(exc.status_code == 409, "rename collision must be 409")
        else:
            raise AssertionError("rename collision must be rejected")

        renamed = await patch_source(
            db,
            admin,
            str(created.id),
            name=f"renamed-{suf}",
            type="ats",
            config={"rate_limit_per_minute": 5},
            ip="127.0.0.1",
        )
        _check(renamed.name == f"renamed-{suf}" and renamed.type == "ats", "rename/type failed")
        _check(renamed.config == {"rate_limit_per_minute": 5}, "config patch failed")

        try:
            await create_source(db, user, name=f"forbidden-{suf}")
        except ApiError as exc:
            _check(exc.status_code == 403, "non-admin source create must be 403")
        else:
            raise AssertionError("non-admin source create must fail")

        await delete_source(db, admin, str(created.id), ip="127.0.0.1")
        try:
            await get_source(db, admin, str(created.id))
        except ApiError as exc:
            _check(exc.status_code == 404, "deleted source must be 404")
        else:
            raise AssertionError("deleted source must not be readable")

        # Audit trail for created/updated/deleted writes.
        audits = await list_audit_logs(db, admin, entity="job_source", limit=200)
        actions = {entry.action for entry in audits}
        _check(
            {"source.created", "source.updated", "source.deleted"} <= actions,
            f"missing source audit actions: {actions}",
        )
        created_audit = next(
            entry
            for entry in audits
            if entry.action == "source.created" and entry.entity_id == str(created.id)
        )
        _check(
            created_audit.actor_id == str(admin.id)
            and created_audit.ip == "127.0.0.1"
            and created_audit.metadata.get("config", {}).get("max_items_per_sync") == 10,
            "source.created audit missing actor/ip/config",
        )

        # Deleting a source keeps its jobs (source_id becomes null).
        await delete_source(db, admin, str(source.id), ip="127.0.0.1")
        fresh_job = await db.scalar(
            select(Job).where(Job.id == job.id).execution_options(populate_existing=True)
        )
        _check(
            fresh_job is not None and fresh_job.source_id is None,
            "jobs must survive source delete",
        )

        summary = await get_feedback_summary(db, admin, limit=10)
        actions = {t.action: t.count for t in summary.totals}
        _check("saved" in actions, "saved feedback missing")
        _check("dismissed" in actions, "dismissed feedback missing")
        _check(actions.get("applied", 0) >= 1, "applied feedback missing")
        _check(
            any(c.company == "Acme" for c in summary.top_saved_companies),
            "top saved missing",
        )
        _check(
            any(c.company == "Globex" for c in summary.top_dismissed_companies),
            "top dismissed missing",
        )
        _check(
            any(
                c.company == f"Initech-{suf}" and c.count >= 1
                for c in summary.top_applied_companies
            ),
            "top applied company missing",
        )
        _check(
            len(summary.recent_signals) <= 10,
            "recent signals must respect limit",
        )
        _check(
            bool(summary.recent_signals)
            and {
                "id",
                "user_id",
                "job_id",
                "action",
                "weight",
                "company",
                "created_at",
            }
            <= set(summary.recent_signals[0]),
            f"recent signal shape incomplete: {summary.recent_signals[:1]}",
        )
        _check(
            summary.recent_signals[0]["company"] == f"Initech-{suf}"
            and summary.recent_signals[0]["action"] == "applied",
            f"newest signal should be first: {summary.recent_signals[0]}",
        )

        limited = await get_feedback_summary(db, admin, limit=1)
        _check(
            len(limited.top_saved_companies) <= 1
            and len(limited.top_dismissed_companies) <= 1
            and len(limited.top_applied_companies) <= 1
            and len(limited.recent_signals) == 1,
            "limit must bound every feedback list",
        )

        try:
            await get_feedback_summary(db, user)
        except ApiError as exc:
            _check(exc.status_code == 403, "non-admin feedback summary must be 403")
        else:
            raise AssertionError("non-admin feedback summary must fail")

        print("admin sources feedback check ok")


if __name__ == "__main__":
    asyncio.run(main())
