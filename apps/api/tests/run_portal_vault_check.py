from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import datetime, timedelta, timezone

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    ApplyAttempt,
    Job,
    JobStatus,
    PortalAccount,
    User,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.integrations.vault import LocalDevVault, VaultError, get_vault
from app.modules.portals.service import (
    connect_portal,
    ensure_seed_adapters,
    load_portal_credential,
    load_portal_session,
    purge_expired_portal_sessions,
    revoke_portal,
    save_portal_credential,
    save_portal_session,
)
from app.modules.portals.vault_store import (
    credential_scope,
    delete_vault_ref,
    session_scope,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


def _profile_key(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        alice = User(
            email=f"vault-alice-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Vault Alice",
            role=UserRole.user,
            status=UserStatus.active,
        )
        bob = User(
            email=f"vault-bob-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Vault Bob",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([alice, bob])
        await db.commit()
        await db.refresh(alice)
        await db.refresh(bob)

        adapters = await ensure_seed_adapters(db)
        await db.commit()
        greenhouse = next(a for a in adapters if a.domain == "greenhouse.io")
        lever = next(a for a in adapters if a.domain == "lever.co")

        connected = await connect_portal(
            db,
            alice,
            str(greenhouse.id),
            consent_version="2026-01",
            login_identifier=f"alice-{suffix}@example.com",
        )
        account = await db.get(PortalAccount, connected.connection_id)
        _check(account is not None, "portal account missing")

        # Attempt-scoped worker hooks: one attempt per (user, job, resume_version).
        job = Job(
            title="Vault Test Engineer",
            description="Test job for attempt-scoped vault reads.",
            apply_url=f"https://greenhouse.io/jobs/vault-test-{suffix}/apply",
            canonical_url=f"https://greenhouse.io/jobs/vault-test-{suffix}",
            content_hash=f"vault-{suffix}",
            status=JobStatus.active,
        )
        db.add(job)
        await db.flush()
        attempt = ApplyAttempt(
            user_id=alice.id,
            job_id=job.id,
            adapter_id=greenhouse.id,
            resume_version=1,
        )
        db.add(attempt)
        await db.commit()
        await db.refresh(attempt)

        secret = {
            "email": f"alice-{suffix}@example.com",
            "password": "super-secret-password",
        }
        await save_portal_credential(db, alice, str(greenhouse.id), credential=secret)
        refreshed = await db.get(PortalAccount, connected.connection_id)
        assert refreshed is not None
        cred_ref = refreshed.credential_ref
        _check(bool(cred_ref and cred_ref.startswith("vault://local_dev/")), "cred ref missing")
        assert cred_ref is not None
        _check("super-secret" not in cred_ref, "credential ref must not contain plaintext")

        vault = get_vault()
        _check(isinstance(vault, LocalDevVault), "local_dev vault expected")
        assert isinstance(vault, LocalDevVault)
        for path in vault.root.glob("*.json"):
            data = path.read_bytes()
            _check(b"super-secret-password" not in data, "vault blob leaked plaintext")
            _check(secret["email"].encode() not in data, "vault blob leaked email")

        loaded = await load_portal_credential(
            db, user_id=str(alice.id), adapter_id=str(greenhouse.id), attempt_id=str(attempt.id)
        )
        _check(loaded == secret, f"credential roundtrip mismatch: {loaded}")

        # Cross-user / wrong-attempt / wrong-adapter scopes fail closed.
        try:
            await load_portal_credential(
                db, user_id=str(bob.id), adapter_id=str(greenhouse.id), attempt_id=str(attempt.id)
            )
        except ApiError as exc:
            _check(exc.status_code == 404, f"cross-user attempt must 404, got {exc.status_code}")
        else:
            _check(False, "cross-user attempt must fail")

        try:
            await load_portal_credential(
                db, user_id=str(alice.id), adapter_id=str(lever.id), attempt_id=str(attempt.id)
            )
        except ApiError as exc:
            _check(exc.status_code == 409, f"adapter mismatch must 409, got {exc.status_code}")
        else:
            _check(False, "adapter mismatch must fail")

        # Sessions: stored under the same envelope scheme with a TTL.
        session_secret = {"cookies": [{"name": "sid", "value": "cookie-secret"}]}
        await save_portal_session(
            db, alice, str(greenhouse.id), session_data=session_secret, ttl_seconds=120
        )
        refreshed = await db.get(PortalAccount, connected.connection_id)
        assert refreshed is not None
        _check(refreshed.status == "active", "session save should mark account active")
        _check(refreshed.session_ref is not None, "session ref missing")
        _check(refreshed.session_expires_at is not None, "session expiry missing")
        assert refreshed.session_ref is not None
        _check("cookie-secret" not in refreshed.session_ref, "session ref leaked plaintext")
        session_ref = refreshed.session_ref

        session = await load_portal_session(
            db, user_id=str(alice.id), adapter_id=str(greenhouse.id), attempt_id=str(attempt.id)
        )
        _check(session == session_secret, f"session roundtrip mismatch: {session}")
        refreshed = await db.get(PortalAccount, connected.connection_id)
        _check(
            refreshed is not None and refreshed.last_used_at is not None,
            "session load should touch last_used_at",
        )

        # Expired session: load purges material and parks the account.
        scope_for_session = session_scope(refreshed)
        refreshed.session_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
        expired_load = await load_portal_session(
            db, user_id=str(alice.id), adapter_id=str(greenhouse.id)
        )
        _check(expired_load is None, "expired session must not load")
        refreshed = await db.get(PortalAccount, connected.connection_id)
        assert refreshed is not None
        _check(
            refreshed.session_ref is None and refreshed.status == "needs_login",
            "expired session must be cleared",
        )
        try:
            vault.open(session_ref, scope=scope_for_session)
        except VaultError as exc:
            _check(exc.reason == "vault_missing", f"expected purged blob, got {exc.reason}")
        else:
            _check(False, "expired session vault material must be deleted")

        # Purge job removes expired refs and leaves fresh sessions alone.
        await save_portal_session(
            db, alice, str(greenhouse.id), session_data=session_secret, ttl_seconds=120
        )
        refreshed = await db.get(PortalAccount, connected.connection_id)
        assert refreshed is not None
        refreshed.session_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        await db.commit()
        purge_result = await purge_expired_portal_sessions(db)
        _check(purge_result["purged"] >= 1, f"expected purge, got {purge_result}")
        refreshed = await db.get(PortalAccount, connected.connection_id)
        _check(
            refreshed is not None and refreshed.session_ref is None,
            "purge job must clear expired session ref",
        )

        await save_portal_session(
            db, alice, str(greenhouse.id), session_data=session_secret, ttl_seconds=600
        )
        fresh_purge = await purge_expired_portal_sessions(db)
        _check(fresh_purge["purged"] == 0, f"fresh session must survive purge: {fresh_purge}")
        keep_session = await load_portal_session(
            db, user_id=str(alice.id), adapter_id=str(greenhouse.id)
        )
        _check(keep_session == session_secret, "fresh session must still load")

        # Revocation purges vault material for both refs and rejects new writes.
        refreshed = await db.get(PortalAccount, connected.connection_id)
        assert refreshed is not None
        old_cred_scope = credential_scope(refreshed)
        old_sess_scope = session_scope(refreshed)
        old_cred_ref = refreshed.credential_ref
        old_sess_ref = refreshed.session_ref
        assert old_cred_ref is not None and old_sess_ref is not None
        await revoke_portal(db, alice, str(greenhouse.id))
        revoked = await db.get(PortalAccount, connected.connection_id)
        assert revoked is not None
        _check(
            revoked.status == "revoked"
            and revoked.credential_ref is None
            and revoked.session_ref is None
            and revoked.session_expires_at is None,
            "revoke must clear refs and expiry",
        )
        for ref, scope in ((old_cred_ref, old_cred_scope), (old_sess_ref, old_sess_scope)):
            try:
                vault.open(ref, scope=scope)
            except VaultError as exc:
                _check(exc.reason == "vault_missing", f"revoke must purge blob: {exc.reason}")
            else:
                _check(False, "revoke must delete vault material")

        try:
            await save_portal_credential(db, alice, str(greenhouse.id), credential=secret)
        except ApiError as exc:
            _check(exc.status_code == 409, f"revoked account write must 409, got {exc.status_code}")
        else:
            _check(False, "revoked account must reject credential writes")

        # Keep storage tidy after the check.
        delete_vault_ref(old_cred_ref)
        delete_vault_ref(old_sess_ref)

    print("portal vault check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
