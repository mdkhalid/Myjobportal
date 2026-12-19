import asyncio
import copy
import uuid

from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import AuditLog, User, UserRole
from app.db.session import async_session_factory
from app.modules.portals.canary import load_canary_fixture
from app.modules.portals.service import (
    ensure_seed_adapters,
    list_adapters_admin,
    run_adapter_canary,
    set_adapter_status,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


async def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        admin = User(
            email=f"canary-admin-{suffix}@example.com",
            password_hash="x",
            full_name="Canary Admin",
            role=UserRole.admin,
        )
        user = User(
            email=f"canary-user-{suffix}@example.com",
            password_hash="x",
            full_name="Canary User",
            role=UserRole.user,
        )
        db.add_all([admin, user])
        await db.commit()
        await db.refresh(admin)
        await db.refresh(user)

        adapters = await ensure_seed_adapters(db)
        await db.commit()
        greenhouse = next(a for a in adapters if a.domain == "greenhouse.io")
        adapter_id = str(greenhouse.id)

        # Non-admin rejected.
        try:
            await run_adapter_canary(db, user, adapter_id)
        except ApiError as exc:
            _check(exc.status_code == 403, f"expected 403, got {exc.status_code}")
        else:
            _check(False, "non-admin must not run canary")

        # Passing canary persists the result and audits it.
        passed = await run_adapter_canary(db, admin, adapter_id)
        _check(passed.canary is not None, "canary result must be returned")
        _check(passed.canary.status == "passed", f"unexpected {passed.canary.status}")
        _check(passed.status == "active", "passing canary must not change active status")
        _check(
            passed.canary.failure_reasons == [],
            f"unexpected failures {passed.canary.failure_reasons}",
        )
        _check(passed.tos_review_status == "not_recorded", "tos status must be exposed")
        pass_audit = await db.scalar(
            select(AuditLog)
            .where(
                AuditLog.actor_id == str(admin.id),
                AuditLog.entity_id == adapter_id,
                AuditLog.action == "adapter.canary_passed",
            )
            .order_by(AuditLog.id.desc())
        )
        _check(pass_audit is not None, "passing canary must be audited")

        # Drift fixture: missing phone label -> drift detected + auto-degraded.
        drift_fixture = copy.deepcopy(load_canary_fixture("greenhouse.io"))
        _check(drift_fixture is not None, "greenhouse fixture must exist")
        drift_fixture["scenarios"][0]["labels"] = ["full name", "email address", "location"]
        drifted = await run_adapter_canary(
            db, admin, adapter_id, fixtures=drift_fixture
        )
        _check(drifted.canary is not None, "drifted canary result missing")
        _check(drifted.canary.status == "drift_detected", "drift must be reported")
        _check(drifted.status == "degraded", "drift must auto-degrade active adapter")
        _check(
            any("missing_field:phone" in r for r in drifted.canary.failure_reasons),
            f"expected missing phone drift, got {drifted.canary.failure_reasons}",
        )
        drift_audit = await db.scalar(
            select(AuditLog)
            .where(
                AuditLog.actor_id == str(admin.id),
                AuditLog.entity_id == adapter_id,
                AuditLog.action == "adapter.canary_drift_detected",
            )
            .order_by(AuditLog.id.desc())
        )
        _check(drift_audit is not None, "drift must be audited")
        _check(
            drift_audit.audit_metadata.get("auto_degraded") is True,
            f"drift audit must flag auto degrade: {drift_audit.audit_metadata}",
        )

        # Passing canary does not auto-restore a degraded adapter; admin re-enables.
        restored = await run_adapter_canary(db, admin, adapter_id)
        _check(
            restored.canary is not None and restored.canary.status == "passed",
            "canary should pass on restored fixture",
        )
        _check(restored.status == "degraded", "canary must not auto-enable adapters")
        active_again = await set_adapter_status(db, admin, adapter_id, "active")
        _check(active_again.status == "active", "admin must be able to re-enable")

        # Disabled kill switch is respected even when drift is detected.
        await set_adapter_status(db, admin, adapter_id, "disabled")
        disabled_drift = await run_adapter_canary(
            db, admin, adapter_id, fixtures=drift_fixture
        )
        _check(
            disabled_drift.status == "disabled",
            "disabled adapter must stay disabled after canary",
        )
        await set_adapter_status(db, admin, adapter_id, "active")

        # Adapter list exposes persisted canary/tos metadata.
        listed = await list_adapters_admin(db, admin)
        listed_greenhouse = next(a for a in listed if a.id == adapter_id)
        _check(
            listed_greenhouse.canary is not None
            and listed_greenhouse.canary.status == "drift_detected",
            "admin list must expose persisted canary result",
        )
        _check(
            listed_greenhouse.tos_review_status == "not_recorded",
            "admin list must expose tos review status",
        )

    print("portal canary check ok")


if __name__ == "__main__":
    asyncio.run(main())
