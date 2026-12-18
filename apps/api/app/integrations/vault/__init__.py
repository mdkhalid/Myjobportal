"""Envelope-encrypted secrets vault integration (F-PORT-06 / F-PLAT-08).

Every secret gets a fresh random 256-bit data-encryption key (DEK); the
secret is encrypted with AES-256-GCM under that DEK, and the DEK is wrapped
with the provider key-encryption key (KEK). The caller stores only the
returned ``vault://local_dev/<id>`` reference in Postgres — never plaintext.

``local_dev`` is a file-backed provider for development/tests (KEK from
``VAULT_LOCAL_KEY`` or derived from ``SECRET_KEY`` when unset). Other
providers (``aws_kms`` / ``vault``) are not wired yet and fail closed.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

KEY_BYTES = 32
NONCE_BYTES = 12
REF_PATTERN = re.compile(r"^vault://local_dev/([a-f0-9]{32})$")


class VaultError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class VaultUnavailableError(VaultError):
    """The vault provider/key is not configured or cannot be reached."""


class VaultNotFoundError(VaultError):
    """The referenced vault record does not exist."""


class Vault(Protocol):
    def seal(self, plaintext: bytes, *, scope: str) -> str: ...

    def open(self, ref: str, *, scope: str) -> bytes: ...

    def delete(self, ref: str) -> None: ...


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(value: object) -> bytes:
    if not isinstance(value, str):
        raise VaultError("vault_corrupt")
    try:
        return base64.b64decode(value, validate=True)
    except Exception as exc:
        raise VaultError("vault_corrupt") from exc


class LocalDevVault:
    """File-backed envelope vault: AES-256-GCM DEK per secret, KEK-wrapped."""

    provider = "local_dev"

    def __init__(self, *, root: str | Path, kek: bytes, key_id: str) -> None:
        if len(kek) != KEY_BYTES:
            raise VaultUnavailableError("vault_key_invalid")
        self.root = Path(root)
        self.key_id = key_id or "local-dev-v1"
        self._aead = AESGCM(kek)
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise VaultUnavailableError("vault_unavailable") from exc

    def _record_path(self, record_id: str) -> Path:
        path = (self.root / f"{record_id}.json").resolve()
        if self.root.resolve() not in path.parents:
            raise VaultError("vault_invalid_ref")
        return path

    def _resolve_ref(self, ref: str) -> Path:
        if not isinstance(ref, str):
            raise VaultError("vault_invalid_ref")
        match = REF_PATTERN.fullmatch(ref)
        if not match:
            raise VaultError("vault_invalid_ref")
        return self._record_path(match.group(1))

    def seal(self, plaintext: bytes, *, scope: str) -> str:
        if not scope:
            raise VaultError("vault_invalid_scope")
        dek = os.urandom(KEY_BYTES)
        data_nonce = os.urandom(NONCE_BYTES)
        ciphertext = AESGCM(dek).encrypt(data_nonce, plaintext, scope.encode("utf-8"))
        wrap_nonce = os.urandom(NONCE_BYTES)
        wrapped_dek = self._aead.encrypt(
            wrap_nonce, dek, f"{self.key_id}|{scope}".encode("utf-8")
        )
        record = {
            "v": 1,
            "key_id": self.key_id,
            "wrap_nonce": _b64(wrap_nonce),
            "wrapped_dek": _b64(wrapped_dek),
            "nonce": _b64(data_nonce),
            "ciphertext": _b64(ciphertext),
        }
        record_id = os.urandom(16).hex()
        path = self._record_path(record_id)
        tmp = path.with_suffix(".tmp")
        payload = json.dumps(record, separators=(",", ":")).encode("utf-8")
        try:
            with open(tmp, "wb") as handle:
                handle.write(payload)
                try:
                    os.chmod(tmp, 0o600)
                except OSError:
                    pass
            os.replace(tmp, path)
        except OSError as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise VaultUnavailableError("vault_write_failed") from exc
        return f"vault://local_dev/{record_id}"

    def open(self, ref: str, *, scope: str) -> bytes:
        if not scope:
            raise VaultError("vault_invalid_scope")
        path = self._resolve_ref(ref)
        if not path.exists():
            raise VaultNotFoundError("vault_missing")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise VaultUnavailableError("vault_read_failed") from exc
        except ValueError as exc:
            raise VaultError("vault_corrupt") from exc
        if not isinstance(record, dict) or record.get("v") != 1:
            raise VaultError("vault_corrupt")
        if record.get("key_id") != self.key_id:
            raise VaultError("vault_key_mismatch")
        wrap_nonce = _unb64(record.get("wrap_nonce"))
        wrapped_dek = _unb64(record.get("wrapped_dek"))
        nonce = _unb64(record.get("nonce"))
        ciphertext = _unb64(record.get("ciphertext"))
        try:
            dek = self._aead.decrypt(
                wrap_nonce, wrapped_dek, f"{self.key_id}|{scope}".encode("utf-8")
            )
            return AESGCM(dek).decrypt(nonce, ciphertext, scope.encode("utf-8"))
        except InvalidTag as exc:
            raise VaultError("vault_decrypt_failed") from exc
        except Exception as exc:
            raise VaultError("vault_decrypt_failed") from exc

    def delete(self, ref: str) -> None:
        path = self._resolve_ref(ref)
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            raise VaultUnavailableError("vault_delete_failed") from exc


def _derive_dev_kek(secret_key: str) -> bytes:
    return hashlib.sha256(f"myjobportal-vault:{secret_key}".encode("utf-8")).digest()


@lru_cache
def _local_kek() -> bytes:
    settings = get_settings()
    raw = (settings.vault_local_key or "").strip()
    if raw:
        try:
            key = base64.b64decode(raw, validate=True)
        except Exception as exc:
            raise VaultUnavailableError("vault_key_invalid") from exc
        if len(key) != KEY_BYTES:
            raise VaultUnavailableError("vault_key_invalid")
        return key
    return _derive_dev_kek(settings.secret_key)


@lru_cache
def get_vault() -> Vault:
    settings = get_settings()
    provider = (settings.vault_provider or "").strip().lower()
    if provider != "local_dev":
        raise VaultUnavailableError(f"vault_provider_unsupported:{provider}")
    root = (
        Path(settings.vault_data_dir)
        if settings.vault_data_dir
        else Path(__file__).resolve().parents[3] / "storage" / "vault"
    )
    return LocalDevVault(
        root=root,
        kek=_local_kek(),
        key_id=settings.vault_key_id or "local-dev-v1",
    )
