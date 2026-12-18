"""Portal credential/session envelope storage helpers (F-PORT-06).

Only opaque vault references are persisted on ``portal_accounts``. Scope
strings bind every ciphertext to the owning user, account, and adapter so a
swapped reference or cross-account read fails authentication.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.db.models import PortalAccount
from app.integrations.vault import VaultError, get_vault


def credential_scope(account: PortalAccount) -> str:
    return f"portal_credential:{account.user_id}:{account.id}:{account.adapter_id}"


def session_scope(account: PortalAccount) -> str:
    return f"portal_session:{account.user_id}:{account.id}:{account.adapter_id}"


def _seal_json(payload: dict[str, Any], scope: str) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return get_vault().seal(raw, scope=scope)


def _open_json(ref: str, scope: str) -> dict[str, Any]:
    raw = get_vault().open(ref, scope=scope)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise VaultError("vault_corrupt") from exc
    if not isinstance(data, dict):
        raise VaultError("vault_corrupt")
    return data


def _metadata(account: PortalAccount) -> dict[str, Any]:
    return {
        "user_id": str(account.user_id),
        "account_id": str(account.id),
        "adapter_id": str(account.adapter_id),
    }


def _validate_metadata(account: PortalAccount, payload: dict[str, Any], *, kind: str) -> None:
    expected = _metadata(account)
    if payload.get("v") != 1 or payload.get("kind") != kind:
        raise VaultError("vault_corrupt")
    for key, value in expected.items():
        if str(payload.get(key)) != value:
            raise VaultError("vault_scope_mismatch")


def _parse_expiry(value: object) -> datetime:
    if not isinstance(value, str):
        raise VaultError("vault_corrupt")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise VaultError("vault_corrupt") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def seal_account_credential(account: PortalAccount, credential: dict[str, Any]) -> str:
    payload = {
        "v": 1,
        "kind": "credential",
        **_metadata(account),
        "credential": credential,
    }
    return _seal_json(payload, credential_scope(account))


def open_account_credential(account: PortalAccount) -> dict[str, Any]:
    if not account.credential_ref:
        raise VaultError("vault_missing")
    payload = _open_json(account.credential_ref, credential_scope(account))
    _validate_metadata(account, payload, kind="credential")
    credential = payload.get("credential")
    if not isinstance(credential, dict):
        raise VaultError("vault_corrupt")
    return credential


def seal_account_session(
    account: PortalAccount,
    session_data: dict[str, Any],
    *,
    expires_at: datetime,
) -> str:
    payload = {
        "v": 1,
        "kind": "session",
        **_metadata(account),
        "expires_at": expires_at.isoformat(),
        "session": session_data,
    }
    return _seal_json(payload, session_scope(account))


def open_account_session(account: PortalAccount) -> dict[str, Any]:
    if not account.session_ref:
        raise VaultError("vault_missing")
    payload = _open_json(account.session_ref, session_scope(account))
    _validate_metadata(account, payload, kind="session")
    expires_at = _parse_expiry(payload.get("expires_at"))
    if expires_at <= datetime.now(timezone.utc):
        raise VaultError("vault_expired")
    session = payload.get("session")
    if not isinstance(session, dict):
        raise VaultError("vault_corrupt")
    return session


def delete_vault_ref(ref: str | None) -> None:
    """Best-effort vault purge; refs are cleared regardless of vault errors."""
    if not ref:
        return
    try:
        get_vault().delete(ref)
    except VaultError:
        pass
