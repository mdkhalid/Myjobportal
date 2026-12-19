from __future__ import annotations

import asyncio
import uuid
from uuid import uuid4

from sqlalchemy import delete, func, select

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    AuditLog,
    FeatureFlag,
    Job,
    Match,
    ParseStatus,
    PortalAdapter,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.integrations.browser.driver import DriverResult
from app.modules.admin.service import list_feature_flags, update_feature_flag
from app.modules.agent.apply_service import start_apply
from app.modules.agent.live_view import create_live_view
from app.modules.batches.schemas import BatchCreateRequest, BatchSelection
from app.modules.batches.service import create_batch, start_batch
from app.modules.feature_flags.service import (
    FLAG_DEFINITIONS,
    flag_default_enabled,
    get_environment_flag,
    normalize_environment,
)
from app.modules.generation.service import (
    PROMPT_VARIANT_VERSION,
    PROMPT_VERSION,
    request_generation,
)
from app.modules.ingestion.base import JobSourceAdapter
from app.modules.ingestion.dto import JobDTO
from app.modules.ingestion.service import ingest_source
from app.modules.memory.service import sync_from_parsed_resume
from app.modules.portals.service import connect_portal, record_consent
from app.modules.resumes.parser import parse_resume_text
from app.modules.saved_searches.service import create_saved_search, evaluate_saved_search


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class ParkingDriver:
    def __init__(self) -> None:
        self.calls = 0

    async def run_apply(self, **kwargs: object) -> DriverResult:
        kwargs.pop("url", None)
        self.calls += 1
        return DriverResult(
            outcome="awaiting_user",
            reason="captcha",
            blocker="captcha",
            final_url="https://example.com/apply",
        )


class NewSourceAdapter(JobSourceAdapter):
    name = "flag-source"
    requires_new_sources_flag = True

    async def fetch(self, cursor: str | None = None):
        _ = cursor
        suffix = uuid.uuid4().hex[:8]
        yield JobDTO(
            title=f"Flagged Source Role {suffix}",
            description="Python backend role",
            apply_url=f"https://flag-source.example.com/apply/{suffix}",
            canonical_url=f"https://flag-source.example.com/apply/{suffix}",
            company_name="Flag Co",
            skills=["python"],
        )


async def _expect_error(
    awaitable_factory, *, status: int, code: str, message: str
) -> None:
    try:
        await awaitable_factory()
    except ApiError as exc:
        _check(
            exc.status_code == status and exc.code == code,
            f"{message}: expected {status}/{code}, got {exc.status_code}/{exc.code}",
        )
    else:
        raise AssertionError(f"{message}: expected ApiError")


async def main() -> int:
    settings = get_settings()
    original_env = settings.env
    env_label = f"flag-{uuid.uuid4().hex[:12]}"
    other_env = f"{env_label}-other"
    suffix = uuid.uuid4().hex[:8]

    async with async_session_factory() as db:
        try:
            await db.execute(delete(FeatureFlag).where(FeatureFlag.environment == env_label))
            await db.commit()

            admin = User(
                email=f"flag-admin-{suffix}@example.com",
                password_hash=hash_password("correct-horse-battery"),
                full_name="Flag Admin",
                role=UserRole.admin,
                status=UserStatus.active,
            )
            member = User(
                email=f"flag-member-{suffix}@example.com",
                password_hash=hash_password("correct-horse-battery"),
                full_name="Flag Member",
                role=UserRole.user,
                status=UserStatus.active,
            )
            db.add_all([admin, member])
            await db.commit()
            await db.refresh(admin)
            await db.refresh(member)

            # Environment validation.
            _check(normalize_environment(" Prod_EU-1 ") == "prod_eu-1", "lowercase env label")
            for bad_env in ("", "BAD ENV", "-leading", "x" * 40):
                try:
                    normalize_environment(bad_env)
                except ApiError as exc:
                    _check(
                        exc.status_code == 422,
                        f"invalid environment {bad_env!r} must be 422, got {exc.status_code}",
                    )
                else:
                    raise AssertionError(f"invalid environment {bad_env!r} accepted")

            # Non-admin cannot list or change flags.
            await _expect_error(
                lambda: list_feature_flags(db, member, environment=env_label),
                status=403,
                code="FORBIDDEN",
                message="non-admin list flags",
            )
            await _expect_error(
                lambda: update_feature_flag(
                    db, member, "auto_apply", enabled=True, environment=env_label
                ),
                status=403,
                code="FORBIDDEN",
                message="non-admin patch flags",
            )

            # Default resolution: every flag falls back to its env setting/default.
            listed = await list_feature_flags(db, admin, environment=env_label)
            _check(len(listed) == len(FLAG_DEFINITIONS), "all flags must be listed")
            by_key = {flag.key: flag for flag in listed}
            for key in FLAG_DEFINITIONS:
                flag = by_key[key]
                _check(flag.environment == env_label, "flag env echoed")
                _check(flag.source == "env", f"{key} default source must be env")
                _check(
                    flag.enabled == flag_default_enabled(key),
                    f"{key} default enabled mismatch",
                )
                _check(flag.default_enabled == flag_default_enabled(key), "default_enabled")
                _check(flag.updated_by is None and flag.updated_at is None, "no update metadata")
            _check(by_key["alerts"].enabled is True, "alerts default on")
            _check(by_key["auto_apply"].enabled is False, "auto_apply default off")

            # Unknown key -> 404.
            await _expect_error(
                lambda: update_feature_flag(
                    db, admin, "not-a-flag", enabled=True, environment=env_label
                ),
                status=404,
                code="FLAG_NOT_FOUND",
                message="unknown flag",
            )

            # Admin update persists DB override and audit row atomically.
            updated = await update_feature_flag(
                db,
                admin,
                "auto_apply",
                enabled=True,
                environment=env_label,
                ip="127.0.0.1",
            )
            _check(updated.enabled is True and updated.source == "db", "update not persisted")
            _check(updated.updated_by == str(admin.id), "updated_by must be admin")
            _check(updated.updated_at is not None, "updated_at must be set")
            audit = await db.scalar(
                select(AuditLog)
                .where(
                    AuditLog.actor_id == str(admin.id),
                    AuditLog.action == "feature_flag.updated",
                    AuditLog.entity == "feature_flag",
                    AuditLog.entity_id == f"{env_label}:auto_apply",
                )
                .order_by(AuditLog.id.desc())
            )
            _check(audit is not None, "flag update must be audited")
            _check(audit.ip == "127.0.0.1", "audit must record ip")
            meta = audit.audit_metadata
            _check(meta.get("environment") == env_label, f"audit env: {meta}")
            _check(meta.get("key") == "auto_apply", "audit key")
            _check(meta.get("enabled") is True, "audit enabled")
            _check(meta.get("previous_enabled") is False, "audit previous enabled")
            _check(meta.get("previous_source") == "env", "audit previous source")

            # Repeating the same value is idempotent, keeps one row, audits prior state.
            again = await update_feature_flag(
                db, admin, "auto_apply", enabled=True, environment=env_label
            )
            _check(again.enabled is True, "idempotent update")
            count_rows = await db.scalar(
                select(func.count(FeatureFlag.id)).where(
                    FeatureFlag.environment == env_label, FeatureFlag.key == "auto_apply"
                )
            )
            _check(count_rows == 1, f"expected 1 flag row, got {count_rows}")
            second_audit = await db.scalar(
                select(AuditLog)
                .where(
                    AuditLog.actor_id == str(admin.id),
                    AuditLog.action == "feature_flag.updated",
                    AuditLog.entity_id == f"{env_label}:auto_apply",
                )
                .order_by(AuditLog.id.desc())
            )
            _check(
                second_audit is not None
                and second_audit.audit_metadata.get("previous_enabled") is True
                and second_audit.audit_metadata.get("previous_source") == "db",
                "second audit must capture db previous state",
            )

            # Environment isolation: env_label override does not leak into other envs.
            _check(
                await get_environment_flag(db, "auto_apply", environment=env_label) is True,
                "db override enabled",
            )
            _check(
                await get_environment_flag(db, "auto_apply", environment=other_env) is False,
                "other environment must fall back to default",
            )
            other_list = await list_feature_flags(db, admin, environment=other_env)
            other_auto = next(f for f in other_list if f.key == "auto_apply")
            _check(other_auto.source == "env" and other_auto.enabled is False, "env isolation")

            # Deployment env-setting fallback honors the process setting.
            original_new_sources = settings.feature_new_sources
            try:
                settings.feature_new_sources = True
                _check(
                    await get_environment_flag(
                        db, "new_sources", environment=other_env
                    )
                    is True,
                    "env setting fallback must resolve",
                )
            finally:
                settings.feature_new_sources = original_new_sources

            # Consumers resolve the flag for the active deployment environment.
            settings.env = env_label

            # Reset auto_apply off for the gate checks.
            await update_feature_flag(
                db, admin, "auto_apply", enabled=False, environment=env_label
            )

            domain = f"flagats-{suffix}.example.com"
            apply_adapter = PortalAdapter(
                id=str(uuid4()),
                domain=domain,
                name="Flag ATS",
                version="1.0.0",
                status="active",
                capabilities=["apply", "guest_apply"],
                config={"tos_review_status": "reviewed"},
            )
            create_adapter = PortalAdapter(
                id=str(uuid4()),
                domain=f"flagcreate-{suffix}.example.com",
                name="Flag Create ATS",
                version="1.0.0",
                status="active",
                capabilities=["create_account", "login"],
                config={"tos_review_status": "not_recorded"},
            )
            db.add_all([apply_adapter, create_adapter])
            await db.flush()

            parsed = parse_resume_text(
                "Flag Tester\n"
                f"flag-user-{suffix}@example.com\n"
                "+91 9000000000\n"
                "Bengaluru\n"
                "Backend Engineer with Python FastAPI experience.\n"
                "Built APIs with FastAPI and PostgreSQL for six years.\n"
            )
            parsed["contact"]["location"] = "Bengaluru"
            resume = Resume(
                user_id=member.id,
                kind=ResumeKind.master,
                title="cv.pdf",
                file_key=f"users/{member.id}/resumes/test/cv.pdf",
                file_mime="application/pdf",
                file_size=100,
                content_hash=uuid.uuid4().hex,
                parse_status=ParseStatus.parsed,
                parsed_json=parsed,
                version=1,
            )
            job = Job(
                title=f"Backend Engineer {suffix}",
                description="Build APIs with Python and FastAPI. PostgreSQL required.",
                apply_url=f"https://{domain}/apply/{suffix}",
                canonical_url=f"https://{domain}/apply/{suffix}",
                content_hash=f"flag-job-{suffix}",
                skills=["python", "fastapi"],
            )
            db.add_all([resume, job])
            await db.flush()
            db.add(UserProfile(user_id=member.id, skills=parsed.get("skills") or []))
            await db.commit()
            await db.refresh(resume)
            await db.refresh(job)

            from app.db.models import MemorySource

            await sync_from_parsed_resume(
                db, str(member.id), parsed, source=MemorySource.user_edit, confirm=True
            )
            await record_consent(
                db,
                member,
                scope="auto_apply",
                version="2026-01",
                granted=True,
                adapter_id=str(apply_adapter.id),
            )
            batch = await create_batch(
                db,
                member,
                BatchCreateRequest(
                    resume_id=str(resume.id),
                    selection=BatchSelection(mode="selected", job_ids=[str(job.id)]),
                ),
            )
            started = await start_batch(db, member, batch.id)
            _check(started.succeeded == 1, f"batch generation failed: {started}")
            item = started.items[0]

            # Dry runs remain available regardless of the auto_apply flag.
            dry = await start_apply(
                db, member, batch_id=batch.id, item_id=item.id, dry_run=True
            )
            _check(dry.stage != "failed", f"dry run must not be blocked: {dry.error}")
            _check(
                dry.evidence.get("checklist", {}).get("auto_apply_enabled") is True,
                "dry-run checklist marks auto_apply n/a as true",
            )

            # Real auto-apply blocked by flag before driver executes.
            blocked_driver = ParkingDriver()
            blocked = await start_apply(
                db,
                member,
                batch_id=batch.id,
                item_id=item.id,
                dry_run=False,
                driver=blocked_driver,
            )
            _check(blocked.stage == "failed", f"flag must block real run: {blocked.stage}")
            _check(
                "auto_apply_disabled" in (blocked.error or ""),
                f"missing auto_apply_disabled: {blocked.error}",
            )
            _check(
                blocked.evidence.get("checklist", {}).get("auto_apply_enabled") is False,
                "checklist must record auto_apply gate false",
            )
            _check(blocked_driver.calls == 0, "driver must not run when flag disabled")
            await _expect_error(
                lambda: create_live_view(db, member, str(blocked.id)),
                status=409,
                code="AUTO_APPLY_DISABLED",
                message="live view gated by auto_apply flag",
            )

            # Enabling the DB flag unblocks the same attempt and live path.
            await update_feature_flag(
                db, admin, "auto_apply", enabled=True, environment=env_label
            )
            allowed_driver = ParkingDriver()
            allowed = await start_apply(
                db,
                member,
                batch_id=batch.id,
                item_id=item.id,
                dry_run=False,
                driver=allowed_driver,
            )
            _check(allowed.stage == "awaiting_user", f"expected park: {allowed}")
            _check(allowed.error is None, f"unexpected error: {allowed.error}")
            _check(allowed_driver.calls == 1, "driver must run once flag enabled")
            _check(
                "auto_apply_disabled" not in (allowed.error or ""),
                "enabled flag must clear violation",
            )

            # Account creation flag gates connect(mode=create).
            await record_consent(
                db,
                member,
                scope="portal_account",
                version="2026-01",
                granted=True,
                adapter_id=str(create_adapter.id),
            )
            await record_consent(
                db,
                member,
                scope="auto_create_accounts",
                version="2026-01",
                granted=True,
                adapter_id=str(create_adapter.id),
            )
            await _expect_error(
                lambda: connect_portal(db, member, str(create_adapter.id), mode="create"),
                status=409,
                code="ACCOUNT_CREATION_DISABLED",
                message="account creation flag default off",
            )
            await update_feature_flag(
                db, admin, "account_creation", enabled=True, environment=env_label
            )
            connected = await connect_portal(
                db, member, str(create_adapter.id), mode="create"
            )
            _check(
                connected.status == "pending_verification",
                f"account creation should work when enabled: {connected}",
            )

            # Alerts flag gates saved-search alert emission.
            match = Match(
                user_id=member.id, job_id=job.id, resume_id=resume.id, score=95.0
            )
            db.add(match)
            await db.commit()
            search = await create_saved_search(
                db,
                member,
                name="All matches",
                filters={},
                min_score=0,
                alerts_enabled=True,
            )
            await update_feature_flag(
                db, admin, "alerts", enabled=False, environment=env_label
            )
            quiet = await evaluate_saved_search(db, member, search.id)
            _check(quiet.candidates >= 1, "candidate still evaluated")
            _check(quiet.alerted == 0, f"alerts flag off must not emit: {quiet}")
            await update_feature_flag(
                db, admin, "alerts", enabled=True, environment=env_label
            )
            loud = await evaluate_saved_search(db, member, search.id)
            _check(loud.alerted == 1, f"alerts flag on must emit once: {loud}")
            _check(loud.job_ids == [str(job.id)], "alert names the match job")

            # New sources flag gates adapters that opt into rollout gating.
            source = NewSourceAdapter()
            await _expect_error(
                lambda: ingest_source(db, source.name, adapter=source),
                status=409,
                code="NEW_SOURCES_DISABLED",
                message="new_sources flag default off",
            )
            await update_feature_flag(
                db, admin, "new_sources", enabled=True, environment=env_label
            )
            ingested = await ingest_source(db, source.name, adapter=source)
            _check(ingested.get("created") == 1, f"new source should ingest: {ingested}")

            # Prompt variants flag selects the variant prompt version/content.
            default_gen = await request_generation(
                db,
                member,
                job_id=str(job.id),
                resume_id=str(resume.id),
                gen_type="cover_letter",
            )
            _check(
                default_gen.status.value == "succeeded",
                f"default generation failed: {default_gen.error}",
            )
            _check(default_gen.prompt_version == PROMPT_VERSION, "default prompt version")
            await update_feature_flag(
                db, admin, "prompt_variants", enabled=True, environment=env_label
            )
            variant_gen = await request_generation(
                db,
                member,
                job_id=str(job.id),
                resume_id=str(resume.id),
                gen_type="cover_letter",
            )
            _check(
                variant_gen.status.value == "succeeded",
                f"variant generation failed: {variant_gen.error}",
            )
            _check(
                variant_gen.prompt_version == PROMPT_VARIANT_VERSION,
                f"variant prompt version: {variant_gen.prompt_version}",
            )
            _check(variant_gen.id != default_gen.id, "variant must use its own idempotency key")
            _check(
                variant_gen.output_json
                and default_gen.output_json
                and variant_gen.output_json.get("summary")
                != default_gen.output_json.get("summary"),
                "variant prompt must change generated summary",
            )
        finally:
            settings.env = original_env
            await db.rollback()
            await db.execute(delete(FeatureFlag).where(FeatureFlag.environment == env_label))
            await db.commit()

    print("feature flags check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
