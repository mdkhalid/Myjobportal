"""Portal adapter allowlist, per-portal consent, and account lifecycle.

Rollout gate (AGENT.md §16): consent is recorded before any account
connection; credentials are never accepted by this API (the deferred live
view owns credential entry) and only vault *references* are stored here.
Disabling an adapter stops new attempts immediately (kill switch).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import (
    Consent,
    ConsentScope,
    PortalAccount,
    PortalAdapter,
    User,
    UserRole,
)
from app.modules.admin.audit import record_audit
from app.modules.portals.schemas import (
    AdapterAdminOut,
    ConnectOut,
    ConsentOut,
    PortalAccountOut,
    PortalAccountSummaryOut,
    PortalOut,
)

ADAPTER_STATUSES = {"active", "degraded", "disabled"}
ACCOUNT_STATUSES = {"active", "needs_login", "locked", "revoked"}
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


async def _portal_out(db: AsyncSession, user: User, adapter: PortalAdapter) -> PortalOut:
    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user.id, PortalAccount.adapter_id == adapter.id
        )
    )
    return PortalOut(
        id=str(adapter.id),
        domain=adapter.domain,
        name=adapter.name,
        version=adapter.version,
        status=adapter.status,
        capabilities=list(adapter.capabilities or []),
        account=_account_summary(account),
        consent_required="create_account" in list(adapter.capabilities or []),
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
    login_identifier: str | None = None,
    ip: str | None = None,
) -> ConnectOut:
    if mode not in ("existing", "create"):
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid mode: {mode}")
    adapter = await _adapter_by_id(db, adapter_id)
    if adapter.status != "active":
        raise ApiError(409, "ADAPTER_DISABLED", "This portal adapter is not active.")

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
    elif not await has_consent(db, str(user.id), "portal_account", str(adapter.id)):
        raise ApiError(409, "CONSENT_REQUIRED", "Record portal_account consent before connecting.")

    account = await db.scalar(
        select(PortalAccount).where(
            PortalAccount.user_id == user.id, PortalAccount.adapter_id == adapter.id
        )
    )
    if account is None:
        account = PortalAccount(
            id=str(uuid4()),
            user_id=str(user.id),
            adapter_id=str(adapter.id),
            login_identifier=login_identifier,
            status="needs_login",
            consented_at=_now(),
        )
        db.add(account)
    else:
        account.status = "needs_login"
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
    # Revocation purges stored vault references and session material.
    account.credential_ref = None
    account.session_ref = None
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
    await db.commit()


async def list_accounts(db: AsyncSession, user: User) -> list[PortalAccountOut]:
    rows = (
        await db.execute(
            select(PortalAccount, PortalAdapter)
            .join(PortalAdapter, PortalAccount.adapter_id == PortalAdapter.id)
            .where(PortalAccount.user_id == user.id)
            .order_by(PortalAccount.updated_at.desc())
        )
    ).all()
    return [
        PortalAccountOut(
            id=str(account.id),
            adapter_id=str(account.adapter_id),
            domain=adapter.domain,
            status=account.status,
            login_identifier=account.login_identifier,
            has_credentials=bool(account.credential_ref or account.session_ref),
            last_used_at=account.last_used_at.isoformat() if account.last_used_at else None,
            consented_at=account.consented_at.isoformat() if account.consented_at else None,
        )
        for account, adapter in rows
    ]


async def list_adapters_admin(db: AsyncSession, admin: User) -> list[AdapterAdminOut]:
    require_admin(admin)
    adapters = await ensure_seed_adapters(db)
    await db.commit()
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
            AdapterAdminOut(**base.model_dump(), account_count=counts.get(str(adapter.id), 0))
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
    return AdapterAdminOut(**base.model_dump(), account_count=int(counts or 0))
