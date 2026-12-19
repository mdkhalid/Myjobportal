import asyncio
import os
import sys
import uuid

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import PortalAccount, User, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.portals.service import (
    connect_portal,
    ensure_seed_adapters,
    has_consent,
    list_portals,
    record_consent,
    require_admin,
    require_enabled_adapter,
    revoke_portal,
    set_adapter_status,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"portals-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Portal Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        admin = User(
            email=f"portals-admin-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Portal Admin",
            role=UserRole.admin,
            status=UserStatus.active,
        )
        db.add_all([user, admin])
        await db.commit()

        adapters = await ensure_seed_adapters(db)
        await db.commit()
        _check(len(adapters) >= 3, f"expected seeded adapters, got {len(adapters)}")
        greenhouse = next(a for a in adapters if a.domain == "greenhouse.io")

        listed = await list_portals(db, user)
        _check(
            all(p.account.status == "not_connected" for p in listed),
            "fresh user must be not_connected everywhere",
        )

        # Allowlist guard: enabled pilot domain passes, unknown domain blocked.
        enabled = await require_enabled_adapter(db, "https://www.greenhouse.io/jobs/1")
        _check(enabled.domain == "greenhouse.io", "allowlist must resolve greenhouse.io")
        try:
            await require_enabled_adapter(db, "https://evil.example.com/apply")
        except ApiError as exc:
            _check(exc.code == "PORTAL_NOT_ALLOWLISTED", f"unexpected code {exc.code}")
        else:
            _check(False, "non-allowlisted domain must be blocked")

        # Connect without consent is refused; with consent_version it records+connects.
        try:
            await connect_portal(db, user, str(greenhouse.id))
        except ApiError as exc:
            _check(exc.status_code == 409, f"expected 409 consent, got {exc.status_code}")
        else:
            _check(False, "connect without consent must fail")

        connected = await connect_portal(
            db,
            user,
            str(greenhouse.id),
            consent_version="2026-01",
            login_identifier=f"user-{suffix}@example.com",
        )
        _check(connected.status == "needs_login", f"expected needs_login, got {connected.status}")
        _check(
            await has_consent(db, str(user.id), "portal_account", str(greenhouse.id)),
            "consent must be recorded by connect",
        )

        # Simulate stored vault refs, then revoke: refs purged, consent flipped.
        account = await db.get(PortalAccount, connected.connection_id)
        _check(account is not None, "portal account must exist")
        account.credential_ref = "vault://secret-ref"
        account.session_ref = "vault://session-ref"
        await db.commit()
        await revoke_portal(db, user, str(greenhouse.id))
        revoked = await db.get(PortalAccount, connected.connection_id)
        _check(revoked is not None and revoked.status == "revoked", "account must be revoked")
        _check(
            revoked.credential_ref is None and revoked.session_ref is None,
            "revoke must purge credential/session refs",
        )
        _check(
            not await has_consent(db, str(user.id), "portal_account", str(greenhouse.id)),
            "revoke must record granted=false consent",
        )

        # Admin kill switch: non-admin rejected, admin disables instantly.
        try:
            require_admin(user)
        except ApiError as exc:
            _check(exc.status_code == 403, f"expected 403, got {exc.status_code}")
        else:
            _check(False, "non-admin must be rejected")

        disabled = await set_adapter_status(db, admin, str(greenhouse.id), "disabled")
        _check(disabled.status == "disabled", "admin disable must apply")
        try:
            await require_enabled_adapter(db, "greenhouse.io")
        except ApiError as exc:
            _check(exc.code == "PORTAL_NOT_ALLOWLISTED", "disabled adapter must block")
        else:
            _check(False, "disabled adapter must fail the allowlist guard")

        # Re-enable for other tests sharing this database.
        await set_adapter_status(db, admin, str(greenhouse.id), "active")

        # Explicit consent endpoint path also works.
        await record_consent(db, user, scope="memory_learning", version="2026-01", granted=True)
        _check(
            await has_consent(db, str(user.id), "memory_learning"),
            "memory_learning consent must read back",
        )

        # F-PORT-03: consented account creation requires capability, feature flag,
        # and a distinct per-portal auto_create_accounts consent.
        ashby = next(a for a in adapters if a.domain == "ashbyhq.com")
        lever = next(a for a in adapters if a.domain == "lever.co")
        try:
            await connect_portal(
                db,
                user,
                str(lever.id),
                mode="create",
                consent_version="create-2026-01",
            )
        except ApiError as exc:
            _check(
                exc.code == "ACCOUNT_CREATION_UNSUPPORTED",
                f"expected unsupported, got {exc.code}",
            )
        else:
            _check(False, "lever must not support account creation")

        os.environ.pop("FEATURE_ACCOUNT_CREATION", None)
        get_settings.cache_clear()
        try:
            await connect_portal(
                db,
                user,
                str(ashby.id),
                mode="create",
                consent_version="create-2026-01",
            )
        except ApiError as exc:
            _check(
                exc.code == "ACCOUNT_CREATION_DISABLED",
                f"expected account creation disabled, got {exc.code}",
            )
        else:
            _check(False, "account creation flag off must fail closed")

        os.environ["FEATURE_ACCOUNT_CREATION"] = "true"
        get_settings.cache_clear()
        await record_consent(
            db,
            user,
            scope="portal_account",
            version="2026-01",
            granted=True,
            adapter_id=str(ashby.id),
        )
        try:
            await connect_portal(db, user, str(ashby.id), mode="create")
        except ApiError as exc:
            _check(
                exc.code == "ACCOUNT_CREATION_CONSENT_REQUIRED",
                f"expected distinct create consent required, got {exc.code}",
            )
        else:
            _check(False, "create mode must require auto_create_accounts consent")

        created = await connect_portal(
            db,
            user,
            str(ashby.id),
            mode="create",
            account_creation_consent_version="create-2026-01",
            login_identifier=f"new-{suffix}@example.com",
        )
        _check(
            created.status == "pending_verification",
            f"expected pending_verification, got {created.status}",
        )
        _check(created.verification_required, "create mode must flag verification required")
        _check(
            created.handoff_reason == "email_or_otp_verification",
            f"unexpected handoff reason {created.handoff_reason}",
        )
        _check(
            await has_consent(db, str(user.id), "auto_create_accounts", str(ashby.id)),
            "auto_create_accounts consent must be recorded by create connect",
        )
        accounts_after = await list_portals(db, user)
        ashby_after = next(p for p in accounts_after if p.id == str(ashby.id))
        _check(
            ashby_after.account.status == "pending_verification",
            f"expected pending verification account, got {ashby_after.account.status}",
        )
        _check(
            ashby_after.account_creation_enabled and ashby_after.account_creation_consent,
            "portal readout must expose account creation availability/consent",
        )

        await revoke_portal(db, user, str(ashby.id))
        _check(
            not await has_consent(db, str(user.id), "auto_create_accounts", str(ashby.id)),
            "revoke must also revoke auto_create_accounts consent",
        )
        revoked_after = await list_portals(db, user)
        ashby_revoked = next(p for p in revoked_after if p.id == str(ashby.id))
        _check(
            ashby_revoked.account.status == "revoked",
            f"expected revoked account, got {ashby_revoked.account.status}",
        )

    print("portals check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
