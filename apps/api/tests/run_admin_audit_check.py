import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    AgentRun,
    AgentStep,
    Batch,
    BatchItem,
    BatchStatus,
    BreakGlassGrant,
    Job,
    PortalAdapter,
    TaskRun,
    TaskStatus,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.admin.service import (
    create_break_glass,
    get_admin_agent_run,
    get_admin_batch,
    get_break_glass_memory,
    list_admin_agent_runs,
    list_admin_batches,
    list_admin_consents,
    list_audit_logs,
    list_break_glass,
    revoke_break_glass,
)
from app.modules.memory.service import create_fact
from app.modules.portals.service import record_consent, set_adapter_status
from app.modules.usage.service import delete_override, upsert_override


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        admin = User(
            email=f"audit-admin-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Audit Admin",
            role=UserRole.admin,
            status=UserStatus.active,
        )
        admin2 = User(
            email=f"audit-admin2-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Second Admin",
            role=UserRole.admin,
            status=UserStatus.active,
        )
        user = User(
            email=f"audit-user-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Audit User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([admin, admin2, user])
        await db.flush()
        db.add_all(
            [
                UserProfile(user_id=admin.id),
                UserProfile(user_id=admin2.id),
                UserProfile(user_id=user.id),
            ]
        )
        await db.commit()
        await db.refresh(admin)
        await db.refresh(user)

        # Seed: consents, a fact, an agent run with steps, a batch with items.
        await record_consent(db, user, scope="memory_learning", version="v1", granted=False)
        await record_consent(db, user, scope="auto_apply", version="v2", granted=True)
        await create_fact(
            db,
            user,
            kind="contact",
            fact_key="contact.email",
            value="audited@example.com",
            source="user_edit",
            confidence=1.0,
        )
        adapter = PortalAdapter(
            id=str(uuid.uuid4()),
            domain=f"audit-{suffix}.example.com",
            name="Audit Adapter",
            version="1.0.0",
            status="active",
            capabilities=["apply"],
            config={},
        )
        run = AgentRun(
            id=str(uuid.uuid4()),
            user_id=str(user.id),
            kind="match",
            status="succeeded",
            input={"resume_id": "secret-resume-id"},
            output={"count": 1},
            model="deterministic-v1",
            steps=1,
            tokens_in=10,
            tokens_out=5,
            cost_usd=0.0,
        )
        batch = Batch(
            id=str(uuid.uuid4()),
            user_id=str(user.id),
            status=BatchStatus.completed,
            selection={},
            options={},
            total=1,
            succeeded=1,
        )
        job = Job(
            id=str(uuid.uuid4()),
            title="Audit Job",
            description="Seeded for the admin audit check.",
            apply_url="https://example.com/apply",
            canonical_url=f"https://example.com/jobs/{suffix}",
            content_hash=f"audit-{suffix}",
        )
        db.add_all([adapter, run, batch, job])
        await db.flush()
        db.add(
            AgentStep(
                run_id=str(run.id),
                idx=0,
                tool="search_jobs",
                input_hash="in-hash",
                output_hash="out-hash",
                evidence_ok=True,
                latency_ms=7,
            )
        )
        db.add(
            BatchItem(
                id=str(uuid.uuid4()),
                batch_id=str(batch.id),
                user_id=str(user.id),
                job_id=str(job.id),
                stage="generated",
                attempts=1,
                position=0,
            )
        )
        await db.commit()

        # Non-admins are rejected everywhere.
        for coro in (
            list_admin_consents(db, user),
            list_audit_logs(db, user),
            list_admin_batches(db, user),
        ):
            try:
                await coro
            except ApiError as exc:
                _check(exc.status_code == 403, f"non-admin must be 403, got {exc.status_code}")
            else:
                _check(False, "non-admin list must raise")

        # Consents console: filters by user/scope/granted-invalid.
        mine = await list_admin_consents(db, admin, user_id=str(user.id))
        _check(len(mine) >= 2 and all(r.user_email == user.email for r in mine), "consent by user")
        denied = await list_admin_consents(db, admin, user_id=str(user.id), granted=False)
        _check(
            len(denied) == 1
            and denied[0].scope == "memory_learning"
            and denied[0].granted is False,
            "consent granted filter",
        )
        try:
            await list_admin_consents(db, admin, scope="nope")
        except ApiError as exc:
            _check(exc.status_code == 422, "invalid scope must be 422")
        else:
            _check(False, "invalid scope must raise")

        # Agent inspection: list without input payloads, detail with hash steps.
        runs = await list_admin_agent_runs(db, admin, user_id=str(user.id))
        _check(len(runs) == 1 and runs[0].user_email == user.email, "agent runs by user")
        _check(not hasattr(runs[0], "input"), "admin run list must not expose input payload")
        detail = await get_admin_agent_run(db, admin, str(run.id))
        _check(
            len(detail.step_records) == 1
            and detail.step_records[0].input_hash == "in-hash"
            and detail.step_records[0].evidence_ok is True,
            "agent detail steps are hash-only",
        )
        try:
            await get_admin_agent_run(db, admin, str(uuid.uuid4()))
        except ApiError as exc:
            _check(exc.status_code == 404, "missing run must be 404")
        else:
            _check(False, "missing run must raise")

        # Batch monitor: filters + detail items.
        batches = await list_admin_batches(db, admin, status="completed")
        _check(any(b.id == str(batch.id) for b in batches), "batch status filter")
        try:
            await list_admin_batches(db, admin, status="nope")
        except ApiError as exc:
            _check(exc.status_code == 422, "invalid batch status must be 422")
        else:
            _check(False, "invalid batch status must raise")
        batch_detail = await get_admin_batch(db, admin, str(batch.id))
        _check(
            len(batch_detail.items) == 1 and batch_detail.items[0].stage == "generated",
            "batch detail items",
        )

        # Existing admin writes are audited.
        await set_adapter_status(db, admin, str(adapter.id), "disabled", ip="127.0.0.1")
        adapter_audits = await list_audit_logs(
            db,
            admin,
            action="adapter.status_changed",
            entity="portal_adapter",
            entity_id=str(adapter.id),
        )
        _check(
            len(adapter_audits) == 1
            and adapter_audits[0].actor_id == str(admin.id)
            and adapter_audits[0].metadata.get("to_status") == "disabled"
            and adapter_audits[0].ip == "127.0.0.1",
            "adapter status change audited",
        )
        await upsert_override(db, admin, str(user.id), {"monthly_generation_limit": 7})
        await delete_override(db, admin, str(user.id))
        quota_audits = await list_audit_logs(db, admin, entity="user", entity_id=str(user.id))
        quota_actions = {row.action for row in quota_audits}
        _check(
            {"quota_override.set", "quota_override.cleared"} <= quota_actions,
            f"quota writes audited, got {quota_actions}",
        )

        # Break-glass: short reason rejected, valid grant gates memory reads.
        try:
            await create_break_glass(db, admin, user_id=str(user.id), reason="short")
        except ApiError as exc:
            _check(exc.status_code == 422, "short reason must be 422")
        else:
            _check(False, "short break-glass reason must raise")

        grant = await create_break_glass(
            db,
            admin,
            user_id=str(user.id),
            reason="support ticket 1234 investigation",
            ttl_minutes=30,
        )
        _check(grant.active and grant.user_email == user.email, "grant created active")

        try:
            await get_break_glass_memory(db, admin, user_id=str(user.id), grant_id=None)
        except ApiError as exc:
            _check(
                exc.status_code == 403 and exc.code == "BREAK_GLASS_REQUIRED",
                "memory without grant must be 403 BREAK_GLASS_REQUIRED",
            )
        else:
            _check(False, "memory without grant must raise")

        memory = await get_break_glass_memory(
            db, admin, user_id=str(user.id), grant_id=grant.id, ip="127.0.0.1"
        )
        _check(
            any(f.get("value") == "audited@example.com" for f in memory.facts),
            "break-glass memory returns the user's facts",
        )
        accessed = await list_audit_logs(db, admin, action="break_glass.accessed")
        _check(
            any(row.metadata.get("grant_id") == grant.id for row in accessed),
            "break-glass access audited with grant id",
        )

        # Another admin cannot use the grant; the owner admin can revoke it.
        try:
            await get_break_glass_memory(db, admin2, user_id=str(user.id), grant_id=grant.id)
        except ApiError as exc:
            _check(exc.status_code == 403, "foreign admin grant use must be 403")
        else:
            _check(False, "foreign admin must not use grant")
        try:
            await revoke_break_glass(db, admin2, grant.id)
        except ApiError as exc:
            _check(exc.status_code == 404, "foreign admin revoke must be 404")
        else:
            _check(False, "foreign admin must not revoke")

        revoked = await revoke_break_glass(db, admin, grant.id)
        _check(not revoked.active and revoked.revoked_at is not None, "grant revoked")
        try:
            await get_break_glass_memory(db, admin, user_id=str(user.id), grant_id=grant.id)
        except ApiError as exc:
            _check(exc.code == "BREAK_GLASS_REVOKED", "revoked grant must be denied as revoked")
        else:
            _check(False, "revoked grant must raise")

        # Expired grants are denied distinctly.
        expired = await create_break_glass(
            db, admin, user_id=str(user.id), reason="support ticket 1234 investigation"
        )
        stored = await db.get(BreakGlassGrant, expired.id)
        assert stored is not None
        stored.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()
        try:
            await get_break_glass_memory(db, admin, user_id=str(user.id), grant_id=expired.id)
        except ApiError as exc:
            _check(exc.code == "BREAK_GLASS_EXPIRED", "expired grant must be denied as expired")
        else:
            _check(False, "expired grant must raise")

        grants = await list_break_glass(db, admin, user_id=str(user.id), active_only=True)
        _check(all(g.active for g in grants), "active_only grants are all active")

        # Task replay failures are audited in audit_logs too.
        failed_task = TaskRun(
            task_name="parse_resume",
            queue="default",
            status=TaskStatus.failed,
            payload={"resume_id": str(uuid.uuid4())},
            user_id=str(user.id),
            correlation_id=str(uuid.uuid4()),
        )
        db.add(failed_task)
        await db.commit()
        from app.modules.matching.tasks_router import replay_task

        try:
            await replay_task(db, admin, str(failed_task.id))
        except ApiError:
            pass
        replay_audits = await list_audit_logs(
            db, admin, action="task.replayed", entity_id=str(failed_task.id)
        )
        _check(
            len(replay_audits) == 1 and replay_audits[0].metadata.get("ok") is False,
            "failed task replay audited",
        )

    print("admin audit check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
