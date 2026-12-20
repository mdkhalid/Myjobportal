"""Portal adapter allowlist, per-portal consent, and account lifecycle.

Rollout gate (AGENT.md §16): consent is recorded before any account
connection; credentials are never accepted by this API (the deferred live
view owns credential entry) and only vault *references* are stored here.
Disabling an adapter stops new attempts immediately (kill switch).
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import (
    ApplyAttempt,
    Consent,
    ConsentScope,
    PortalAccount,
    PortalAdapter,
    User,
    UserRole,
)
from app.integrations.vault import VaultError, VaultNotFoundError
from app.modules.admin.audit import record_audit
from app.modules.feature_flags.service import get_environment_flag
from app.modules.notifications.service import publish_notification
from app.modules.portals.schemas import (
    AdapterAdminOut,
    AdapterCanaryOut,
    AdapterMetricsOut,
    ConnectOut,
    ConsentOut,
    PortalAccountOut,
    PortalAccountSummaryOut,
    PortalOut,
)
from app.modules.portals.vault_store import (
    delete_vault_ref,
    open_account_credential,
    open_account_session,
    seal_account_credential,
    seal_account_session,
)

ADAPTER_STATUSES = {"active", "degraded", "disabled"}
ACCOUNT_STATUSES = {"active", "needs_login", "pending_verification", "locked", "revoked"}
CAPABILITIES = {"apply", "create_account", "login", "guest_apply", "otp", "captcha"}

# Pilot allowlist. ToS/legal review status is recorded honestly in config;
# an adapter must not be enabled for real submissions until reviewed.
DEFAULT_ADAPTERS: list[dict[str, Any]] = [
    {
        "domain": "greenhouse.io",
        "name": "Greenhouse",
        "version": "1.0.0",
        "capabilities": ["apply", "guest_apply", "login"],
        "config": {"tos_review_status": "not_recorded"},
    },
    {
        "domain": "lever.co",
        "name": "Lever",
        "version": "1.0.0",
        "capabilities": ["apply", "guest_apply", "login"],
        "config": {"tos_review_status": "not_recorded"},
    },
    {
        "domain": "ashbyhq.com",
        "name": "Ashby",
        "version": "1.0.0",
        "capabilities": ["apply", "guest_apply", "login", "create_account"],
        "config": {"tos_review_status": "not_recorded"},
    },
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_domain(value: str) -> str:
    """Reduce a URL or host-ish string to a bare lowercase domain."""
    text = value.strip().lower()
    if "://" in text:
        host = urlparse(text).hostname or ""
        return host.removeprefix("www.")
    host = re.split(r"[/?#]", text, maxsplit=1)[0]
    host = host.split(":")[0]
    return host.removeprefix("www.")


def require_admin(user: User) -> None:
    role = user.role.value if isinstance(user.role, UserRole) else str(user.role)
    if role != "admin":
        raise ApiError(403, "FORBIDDEN", "Admin role required.")


def _scope_value(scope: object) -> str:
    return scope.value if isinstance(scope, ConsentScope) else str(scope)


def _parse_scope(scope: str) -> ConsentScope:
    try:
        return ConsentScope(scope)
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid consent scope: {scope}") from exc


async def ensure_seed_adapters(db: AsyncSession) -> list[PortalAdapter]:
    existing = {str(row.domain): row for row in (await db.scalars(select(PortalAdapter))).all()}
    created = False
    for spec in DEFAULT_ADAPTERS:
        if spec["domain"] in existing:
            continue
        adapter = PortalAdapter(
            id=str(uuid4()),
            domain=spec["domain"],
            name=spec["name"],
            version=spec["version"],
            status="active",
            capabilities=list(spec["capabilities"]),
            config=dict(spec["config"]),
        )
        db.add(adapter)
        existing[spec["domain"]] = adapter
        created = True
    if created:
        await db.flush()
    return [existing[spec["domain"]] for spec in DEFAULT_ADAPTERS] + [
        adapter
        for domain, adapter in existing.items()
        if domain not in {spec["domain"] for spec in DEFAULT_ADAPTERS}
    ]


async def _adapter_by_id(db: AsyncSession, adapter_id: str) -> PortalAdapter:
    adapter = await db.get(PortalAdapter, adapter_id)
    if adapter is None:
        raise ApiError(404, "NOT_FOUND", "Portal adapter not found.")
    return adapter


async def require_enabled_adapter(db: AsyncSession, domain_or_url: str) -> PortalAdapter:
    """Allowlist guard: navigation/submission requires an enabled adapter."""
    domain = normalize_domain(domain_or_url)
    adapter = await db.scalar(select(PortalAdapter).where(PortalAdapter.domain == domain))
    if adapter is None or adapter.status != "active":
        raise ApiError(403, "PORTAL_NOT_ALLOWLISTED", f"No enabled adapter for domain: {domain}")
    return adapter


async def record_consent(
    db: AsyncSession,
    user: User,
    *,
    scope: str,
    version: str,
    granted: bool = True,
    adapter_id: str | None = None,
    ip: str | None = None,
    commit: bool = True,
) -> Consent:
    parsed_scope = _parse_scope(scope)
    if adapter_id:
        await _adapter_by_id(db, adapter_id)
    consent = Consent(
        id=str(uuid4()),
        user_id=str(user.id),
        scope=parsed_scope,
        adapter_id=adapter_id,
        granted=granted,
        version=version,
        ip=ip,
    )
    db.add(consent)
    if commit:
        await db.commit()
        await db.refresh(consent)
    else:
        await db.flush()
    return consent


async def has_consent(
    db: AsyncSession,
    user_id: str,
    scope: str,
    adapter_id: str | None = None,
) -> bool:
    parsed_scope = _parse_scope(scope)
    stmt = (
        select(Consent)
        .where(Consent.user_id == user_id, Consent.scope == parsed_scope)
        .order_by(Consent.created_at.desc(), Consent.id.desc())
    )
    if adapter_id is not None:
        stmt = stmt.where(Consent.adapter_id == adapter_id)
    latest = await db.scalar(stmt)
    return bool(latest and latest.granted)


async def list_consents(db: AsyncSession, user: User) -> list[ConsentOut]:
    rows = list(
        (
            await db.scalars(
                select(Consent)
                .where(Consent.user_id == user.id)
                .order_by(Consent.created_at.desc(), Consent.id.desc())
            )
        ).all()
    )
    seen: set[tuple[str, str | None]] = set()
    items: list[ConsentOut] = []
    for row in rows:
        key = (_scope_value(row.scope), str(row.adapter_id) if row.adapter_id else None)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            ConsentOut(
                id=str(row.id),
                scope=key[0],
                adapter_id=key[1],
                granted=bool(row.granted),
                version=row.version,
                created_at=row.created_at.isoformat() if row.created_at else None,
            )
        )
    return items


def _account_summary(account: PortalAccount | None) -> PortalAccountSummaryOut:
    if account is None:
        return PortalAccountSummaryOut(status="not_connected")
    return PortalAccountSummaryOut(
        status=account.status,
        last_used_at=account.last_used_at.isoformat() if account.last_used_at else None,
    )


def _account_creation_enabled(adapter: PortalAdapter, *, flag_enabled: bool) -> bool:
    return bool(
        flag_enabled
        and adapter.status == "active"
        and "create_account" in list(adapter.capabilities or [])
    )


async def _portal_out(db: AsyncSession, user: User, adapter: PortalAdapter) -> PortalOut:
    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user.id, PortalAccount.adapter_id == adapter.id
        )
    )
    create_consent = await has_consent(
        db, str(user.id), "auto_create_accounts", str(adapter.id)
    )
    creation_flag = await get_environment_flag(db, "account_creation")
    return PortalOut(
        id=str(adapter.id),
        domain=adapter.domain,
        name=adapter.name,
        version=adapter.version,
        status=adapter.status,
        capabilities=list(adapter.capabilities or []),
        account=_account_summary(account),
        consent_required="create_account" in list(adapter.capabilities or []),
        account_creation_enabled=_account_creation_enabled(
            adapter, flag_enabled=creation_flag
        ),
        account_creation_consent=create_consent,
    )


async def list_portals(db: AsyncSession, user: User) -> list[PortalOut]:
    adapters = await ensure_seed_adapters(db)
    await db.commit()
    return [await _portal_out(db, user, adapter) for adapter in adapters]


async def connect_portal(
    db: AsyncSession,
    user: User,
    adapter_id: str,
    *,
    mode: str = "existing",
    consent_version: str | None = None,
    account_creation_consent_version: str | None = None,
    login_identifier: str | None = None,
    ip: str | None = None,
) -> ConnectOut:
    if mode not in ("existing", "create"):
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid mode: {mode}")
    adapter = await _adapter_by_id(db, adapter_id)
    if adapter.status != "active":
        raise ApiError(409, "ADAPTER_DISABLED", "This portal adapter is not active.")

    capabilities = list(adapter.capabilities or [])
    if mode == "create":
        if "create_account" not in capabilities:
            raise ApiError(
                409,
                "ACCOUNT_CREATION_UNSUPPORTED",
                "This portal adapter does not support account creation.",
            )
        if not await get_environment_flag(db, "account_creation"):
            raise ApiError(
                409,
                "ACCOUNT_CREATION_DISABLED",
                "Account creation is disabled by the feature flag.",
            )

    has_portal_consent = bool(
        consent_version
        or await has_consent(db, str(user.id), "portal_account", str(adapter.id))
    )
    creation_consent_ok = True
    if mode == "create":
        creation_consent_ok = bool(
            account_creation_consent_version
            or await has_consent(
                db, str(user.id), "auto_create_accounts", str(adapter.id)
            )
        )

    # Validate every required consent before recording anything so a failed
    # create attempt cannot leave partial consents behind.
    if mode == "create" and not creation_consent_ok:
        raise ApiError(
            409,
            "ACCOUNT_CREATION_CONSENT_REQUIRED",
            "Record auto_create_accounts consent for this portal before creating an account.",
        )
    if not has_portal_consent:
        raise ApiError(409, "CONSENT_REQUIRED", "Record portal_account consent before connecting.")

    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user.id, PortalAccount.adapter_id == adapter.id
        )
    )
    if mode == "create" and account is not None and account.status == "active":
        raise ApiError(
            409,
            "ACCOUNT_ALREADY_ACTIVE",
            "A portal account is already active; use existing mode to reconnect.",
        )

    if consent_version:
        await record_consent(
            db,
            user,
            scope="portal_account",
            version=consent_version,
            granted=True,
            adapter_id=str(adapter.id),
            ip=ip,
            commit=False,
        )
    if mode == "create" and account_creation_consent_version:
        await record_consent(
            db,
            user,
            scope="auto_create_accounts",
            version=account_creation_consent_version,
            granted=True,
            adapter_id=str(adapter.id),
            ip=ip,
            commit=False,
        )

    next_status = "pending_verification" if mode == "create" else "needs_login"
    if account is None:
        account = PortalAccount(
            id=str(uuid4()),
            user_id=str(user.id),
            adapter_id=str(adapter.id),
            login_identifier=login_identifier,
            status=next_status,
            consented_at=_now(),
        )
        db.add(account)
    else:
        account.status = next_status
        account.consented_at = _now()
        if login_identifier is not None:
            account.login_identifier = login_identifier
    await db.commit()
    await db.refresh(account)
    return ConnectOut(
        connection_id=str(account.id),
        status=str(account.status),
        live_view_url=None,
        expires_at=None,
        verification_required=mode == "create",
        handoff_reason=(
            "email_or_otp_verification"
            if mode == "create"
            else None
        ),
    )


async def revoke_portal(
    db: AsyncSession, user: User, adapter_id: str, ip: str | None = None
) -> None:
    adapter = await _adapter_by_id(db, adapter_id)
    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user.id, PortalAccount.adapter_id == adapter.id
        )
    )
    if account is None:
        raise ApiError(404, "NOT_FOUND", "Portal account not found.")
    account.status = "revoked"
    # Revocation purges stored vault material and references.
    delete_vault_ref(account.credential_ref)
    delete_vault_ref(account.session_ref)
    account.credential_ref = None
    account.session_ref = None
    account.session_expires_at = None
    await record_consent(
        db,
        user,
        scope="portal_account",
        version="revoked",
        granted=False,
        adapter_id=str(adapter.id),
        ip=ip,
        commit=False,
    )
    if await has_consent(db, str(user.id), "auto_create_accounts", str(adapter.id)):
        await record_consent(
            db,
            user,
            scope="auto_create_accounts",
            version="revoked",
            granted=False,
            adapter_id=str(adapter.id),
            ip=ip,
            commit=False,
        )
    await db.commit()


def _account_out(account: PortalAccount, adapter: PortalAdapter) -> PortalAccountOut:
    return PortalAccountOut(
        id=str(account.id),
        adapter_id=str(account.adapter_id),
        domain=adapter.domain,
        status=account.status,
        login_identifier=account.login_identifier,
        has_credentials=bool(account.credential_ref or account.session_ref),
        session_expires_at=(
            account.session_expires_at.isoformat() if account.session_expires_at else None
        ),
        last_used_at=account.last_used_at.isoformat() if account.last_used_at else None,
        consented_at=account.consented_at.isoformat() if account.consented_at else None,
    )


async def list_accounts(db: AsyncSession, user: User) -> list[PortalAccountOut]:
    rows = (
        await db.execute(
            select(PortalAccount, PortalAdapter)
            .join(PortalAdapter, PortalAccount.adapter_id == PortalAdapter.id)
            .where(PortalAccount.user_id == user.id)
            .order_by(PortalAccount.updated_at.desc())
        )
    ).all()
    return [_account_out(account, adapter) for account, adapter in rows]


async def _owned_account(
    db: AsyncSession, user: User, adapter_id: str
) -> tuple[PortalAccount, PortalAdapter]:
    adapter = await _adapter_by_id(db, adapter_id)
    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user.id, PortalAccount.adapter_id == adapter.id
        )
    )
    if account is None:
        raise ApiError(404, "NOT_FOUND", "Portal account not found.")
    return account, adapter


async def _validate_attempt_scope(
    db: AsyncSession, *, user_id: str, adapter_id: str, attempt_id: str | None
) -> None:
    if attempt_id is None:
        return
    attempt = await db.get(ApplyAttempt, attempt_id)
    if attempt is None or str(attempt.user_id) != str(user_id):
        raise ApiError(404, "NOT_FOUND", "Apply attempt not found.")
    if attempt.adapter_id is not None and str(attempt.adapter_id) != str(adapter_id):
        raise ApiError(
            409, "INVALID_STATE", "Apply attempt is bound to a different portal adapter."
        )


async def save_portal_credential(
    db: AsyncSession,
    user: User,
    adapter_id: str,
    *,
    credential: dict[str, Any],
) -> PortalAccountOut:
    """Worker-only: envelope-encrypt a portal credential and store its ref."""
    account, adapter = await _owned_account(db, user, adapter_id)
    if account.status == "revoked":
        raise ApiError(409, "INVALID_STATE", "Revoked portal accounts cannot store credentials.")
    try:
        ref = seal_account_credential(account, credential)
    except VaultError as exc:
        raise ApiError(503, "VAULT_UNAVAILABLE", "Secret vault is unavailable.") from exc
    old_ref = account.credential_ref
    account.credential_ref = ref
    if old_ref and old_ref != ref:
        delete_vault_ref(old_ref)
    await db.commit()
    await db.refresh(account)
    return _account_out(account, adapter)


async def save_portal_session(
    db: AsyncSession,
    user: User,
    adapter_id: str,
    *,
    session_data: dict[str, Any],
    ttl_seconds: int | None = None,
) -> PortalAccountOut:
    """Worker-only: envelope-encrypt a logged-in browser session with a TTL."""
    account, adapter = await _owned_account(db, user, adapter_id)
    if account.status == "revoked":
        raise ApiError(409, "INVALID_STATE", "Revoked portal accounts cannot store sessions.")
    ttl = (
        int(ttl_seconds)
        if ttl_seconds is not None
        else int(get_settings().portal_session_ttl_seconds)
    )
    if ttl <= 0:
        raise ApiError(422, "VALIDATION_ERROR", "Session TTL must be positive.")
    ttl = min(ttl, 7 * 86400)
    expires_at = _now() + timedelta(seconds=ttl)
    try:
        ref = seal_account_session(account, session_data, expires_at=expires_at)
    except VaultError as exc:
        raise ApiError(503, "VAULT_UNAVAILABLE", "Secret vault is unavailable.") from exc
    old_ref = account.session_ref
    account.session_ref = ref
    account.session_expires_at = expires_at
    account.status = "active"
    if old_ref and old_ref != ref:
        delete_vault_ref(old_ref)
    await db.commit()
    await db.refresh(account)
    return _account_out(account, adapter)


async def load_portal_credential(
    db: AsyncSession,
    *,
    user_id: str,
    adapter_id: str,
    attempt_id: str | None = None,
) -> dict[str, Any] | None:
    """Worker-only: decrypt a credential for one attempt (fail closed)."""
    await _validate_attempt_scope(
        db, user_id=user_id, adapter_id=adapter_id, attempt_id=attempt_id
    )
    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user_id, PortalAccount.adapter_id == adapter_id
        )
    )
    if (
        account is None
        or account.status in ("revoked", "locked")
        or not account.credential_ref
    ):
        return None
    try:
        credential = open_account_credential(account)
    except VaultNotFoundError:
        account.credential_ref = None
        await db.commit()
        return None
    except VaultError as exc:
        raise ApiError(
            503, "VAULT_UNAVAILABLE", "Stored portal credential could not be decrypted."
        ) from exc
    account.last_used_at = _now()
    await db.commit()
    return credential


async def load_portal_session(
    db: AsyncSession,
    *,
    user_id: str,
    adapter_id: str,
    attempt_id: str | None = None,
) -> dict[str, Any] | None:
    """Worker-only: decrypt a non-expired session for one attempt."""
    await _validate_attempt_scope(
        db, user_id=user_id, adapter_id=adapter_id, attempt_id=attempt_id
    )
    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user_id, PortalAccount.adapter_id == adapter_id
        )
    )
    if account is None or account.status in ("revoked", "locked") or not account.session_ref:
        return None
    now = _now()
    expiry = account.session_expires_at
    if expiry is not None and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry is None or expiry <= now:
        delete_vault_ref(account.session_ref)
        account.session_ref = None
        account.session_expires_at = None
        if account.status == "active":
            account.status = "needs_login"
        await db.commit()
        return None
    try:
        session = open_account_session(account)
    except VaultNotFoundError:
        account.session_ref = None
        account.session_expires_at = None
        if account.status == "active":
            account.status = "needs_login"
        await db.commit()
        return None
    except VaultError as exc:
        if exc.reason == "vault_expired":
            delete_vault_ref(account.session_ref)
            account.session_ref = None
            account.session_expires_at = None
            if account.status == "active":
                account.status = "needs_login"
            await db.commit()
            return None
        raise ApiError(
            503, "VAULT_UNAVAILABLE", "Stored portal session could not be decrypted."
        ) from exc
    account.last_used_at = now
    await db.commit()
    return session


async def purge_expired_portal_sessions(
    db: AsyncSession, *, now: datetime | None = None
) -> dict[str, int]:
    """Purge expired session vault material and clear their refs."""
    moment = now or _now()
    rows = list(
        (
            await db.scalars(
                select(PortalAccount).where(PortalAccount.session_ref.is_not(None))
            )
        ).all()
    )
    purged = 0
    for account in rows:
        expiry = account.session_expires_at
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry is not None and expiry > moment:
            continue
        delete_vault_ref(account.session_ref)
        account.session_ref = None
        account.session_expires_at = None
        if account.status == "active":
            account.status = "needs_login"
        purged += 1
    if purged:
        await db.commit()
    return {"checked": len(rows), "purged": purged}


_TERMINAL_APPLY_STAGES = {"submitted", "failed", "skipped", "cancelled"}


def _stage_value(stage: Any) -> str:
    return stage.value if hasattr(stage, "value") else str(stage)


def _metrics_from_attempts(attempts: list[Any], window_days: int) -> AdapterMetricsOut:
    """Aggregate real (non-dry-run) apply attempts into adapter metrics."""
    counts: dict[str, int] = defaultdict(int)
    latencies: list[float] = []
    for attempt in attempts:
        evidence = attempt.evidence or {}
        if isinstance(evidence, dict) and evidence.get("dry_run"):
            continue
        stage = _stage_value(attempt.stage)
        counts[stage] += 1
        if stage in _TERMINAL_APPLY_STAGES and attempt.created_at and attempt.updated_at:
            latencies.append(
                max(0.0, (attempt.updated_at - attempt.created_at).total_seconds() * 1000)
            )

    total = sum(counts.values())
    terminal = sum(counts[stage] for stage in _TERMINAL_APPLY_STAGES)
    submitted = counts["submitted"]
    handoffs = counts["awaiting_user"]
    return AdapterMetricsOut(
        window_days=window_days,
        attempts=total,
        submitted=submitted,
        failed=counts["failed"],
        handoffs=handoffs,
        success_rate=round(submitted / terminal, 4) if terminal else 0.0,
        handoff_rate=round(handoffs / total, 4) if total else 0.0,
        avg_latency_ms=round(sum(latencies) / len(latencies), 1) if latencies else None,
    )


async def _recent_attempts(
    db: AsyncSession, *, adapter_id: str | None = None, days: int = 30
) -> list[ApplyAttempt]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = select(ApplyAttempt).where(ApplyAttempt.created_at >= since)
    if adapter_id is not None:
        stmt = stmt.where(ApplyAttempt.adapter_id == adapter_id)
    return list((await db.scalars(stmt)).all())


async def adapter_metrics_by_adapter(
    db: AsyncSession, *, days: int = 30
) -> dict[str, AdapterMetricsOut]:
    grouped: dict[str, list[ApplyAttempt]] = defaultdict(list)
    for attempt in await _recent_attempts(db, days=days):
        if attempt.adapter_id is not None:
            grouped[str(attempt.adapter_id)].append(attempt)
    return {
        adapter_id: _metrics_from_attempts(attempts, days)
        for adapter_id, attempts in grouped.items()
    }


async def adapter_metrics(
    db: AsyncSession, *, adapter_id: str, days: int = 30
) -> AdapterMetricsOut:
    return _metrics_from_attempts(
        await _recent_attempts(db, adapter_id=adapter_id, days=days), days
    )


def _adapter_admin_out(
    base: PortalOut,
    adapter: PortalAdapter,
    account_count: int,
    metrics: AdapterMetricsOut,
) -> AdapterAdminOut:
    config = dict(adapter.config or {})
    raw_tos = config.get("tos_review_status")
    canary_out: AdapterCanaryOut | None = None
    raw_canary = config.get("canary")
    if isinstance(raw_canary, dict):
        try:
            canary_out = AdapterCanaryOut.model_validate(raw_canary)
        except ValidationError:
            canary_out = None
    return AdapterAdminOut(
        **base.model_dump(),
        account_count=account_count,
        tos_review_status=str(raw_tos) if raw_tos not in (None, "") else None,
        canary=canary_out,
        metrics=metrics,
    )


async def list_adapters_admin(
    db: AsyncSession, admin: User, *, window_days: int = 30
) -> list[AdapterAdminOut]:
    require_admin(admin)
    adapters = await ensure_seed_adapters(db)
    await db.commit()
    metrics = await adapter_metrics_by_adapter(db, days=window_days)
    counts = {
        str(adapter_id): int(count)
        for adapter_id, count in (
            await db.execute(
                select(PortalAccount.adapter_id, func.count(PortalAccount.id)).group_by(
                    PortalAccount.adapter_id
                )
            )
        ).all()
    }
    items: list[AdapterAdminOut] = []
    for adapter in adapters:
        base = await _portal_out(db, admin, adapter)
        items.append(
            _adapter_admin_out(
                base,
                adapter,
                counts.get(str(adapter.id), 0),
                metrics.get(str(adapter.id), AdapterMetricsOut(window_days=window_days)),
            )
        )
    return items


async def set_adapter_status(
    db: AsyncSession, admin: User, adapter_id: str, status: str, ip: str | None = None
) -> AdapterAdminOut:
    require_admin(admin)
    if status not in ADAPTER_STATUSES:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid adapter status: {status}")
    adapter = await _adapter_by_id(db, adapter_id)
    previous = adapter.status
    adapter.status = status
    await record_audit(
        db,
        actor_id=str(admin.id),
        action="adapter.status_changed",
        entity="portal_adapter",
        entity_id=str(adapter.id),
        metadata={"from_status": previous, "to_status": status, "domain": adapter.domain},
        ip=ip,
    )
    await db.commit()
    await db.refresh(adapter)
    counts = await db.scalar(
        select(func.count(PortalAccount.id)).where(PortalAccount.adapter_id == adapter.id)
    )
    base = await _portal_out(db, admin, adapter)
    return _adapter_admin_out(
        base,
        adapter,
        int(counts or 0),
        await adapter_metrics(db, adapter_id=str(adapter.id)),
    )


async def run_adapter_canary(
    db: AsyncSession,
    admin: User,
    adapter_id: str,
    ip: str | None = None,
    *,
    fixtures: dict[str, Any] | None = None,
) -> AdapterAdminOut:
    """Run offline fixture canary/drift checks for an adapter (F-ADM-06)."""
    # Imported lazily: canary imports normalize_domain from this module.
    from app.modules.portals.canary import run_canary

    require_admin(admin)
    adapter = await _adapter_by_id(db, adapter_id)
    result = await run_canary(adapter, fixtures=fixtures)
    ran_at = _now().isoformat()
    config = dict(adapter.config or {})
    config["canary"] = {
        "status": result.status,
        "ran_at": ran_at,
        "fixture_version": result.fixture_version,
        "adapter_version": result.adapter_version,
        "failure_reasons": list(result.failure_reasons),
        "checks": [
            {"name": check.name, "ok": check.ok, "detail": check.detail}
            for check in result.checks
        ],
    }
    adapter.config = config

    previous_status = adapter.status
    new_status = previous_status
    auto_degraded = False
    if result.status == "drift_detected" and previous_status == "active":
        adapter.status = "degraded"
        new_status = "degraded"
        auto_degraded = True

    action = {
        "passed": "adapter.canary_passed",
        "drift_detected": "adapter.canary_drift_detected",
        "unsupported": "adapter.canary_unsupported",
    }.get(result.status, "adapter.canary_unsupported")
    await record_audit(
        db,
        actor_id=str(admin.id),
        action=action,
        entity="portal_adapter",
        entity_id=str(adapter.id),
        metadata={
            "domain": adapter.domain,
            "canary_status": result.status,
            "fixture_version": result.fixture_version,
            "adapter_version": result.adapter_version,
            "failure_reasons": list(result.failure_reasons),
            "from_status": previous_status,
            "to_status": new_status,
            "auto_degraded": auto_degraded,
        },
        ip=ip,
    )
    await db.commit()

    # F-PORT-07: route drift alerts via notification
    if result.status == "drift_detected":
        await publish_notification(
            db,
            user_id=str(admin.id),
            type="adapter.drift_detected",
            title="Adapter drift detected",
            body=(
                f"Adapter {adapter.domain} has drift: "
                f"{', '.join(result.failure_reasons) or 'unknown'}."
            ),
            payload={
                "adapter_id": str(adapter.id),
                "domain": adapter.domain,
                "canary_status": result.status,
                "fixture_version": result.fixture_version,
                "failure_reasons": list(result.failure_reasons),
                "checks": [{"name": c.name, "ok": c.ok} for c in result.checks],
            },
        )

    await db.refresh(adapter)

    counts = await db.scalar(
        select(func.count(PortalAccount.id)).where(PortalAccount.adapter_id == adapter.id)
    )
    base = await _portal_out(db, admin, adapter)
    return _adapter_admin_out(
        base,
        adapter,
        int(counts or 0),
        await adapter_metrics(db, adapter_id=str(adapter.id)),
    )
