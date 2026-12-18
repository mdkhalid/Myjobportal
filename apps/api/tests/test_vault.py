import base64
import json
from types import SimpleNamespace

import pytest

from app.integrations import vault as vault_module
from app.integrations.vault import (
    LocalDevVault,
    VaultError,
    VaultNotFoundError,
    VaultUnavailableError,
)

SCOPE = "portal_credential:user:account:adapter"


def _vault(tmp_path, *, kek: bytes = b"k" * 32, key_id: str = "test-v1") -> LocalDevVault:
    return LocalDevVault(root=tmp_path, kek=kek, key_id=key_id)


def test_seal_open_roundtrip_uses_random_dek_and_hides_plaintext(tmp_path) -> None:
    vault = _vault(tmp_path)
    secret = b"super-secret-password"
    ref = vault.seal(secret, scope=SCOPE)
    assert ref.startswith("vault://local_dev/")
    assert "super-secret" not in ref

    files = list(tmp_path.iterdir())
    assert len(files) == 1
    raw = files[0].read_bytes()
    assert secret not in raw
    assert "super-secret" not in raw.decode("utf-8", errors="ignore")

    assert vault.open(ref, scope=SCOPE) == secret
    other_ref = vault.seal(secret, scope=SCOPE)
    assert other_ref != ref
    assert vault.open(other_ref, scope=SCOPE) == secret


def test_wrong_scope_key_mismatch_and_tamper_fail(tmp_path) -> None:
    vault = _vault(tmp_path)
    ref = vault.seal(b"data", scope=SCOPE)

    with pytest.raises(VaultError) as exc_info:
        vault.open(ref, scope="other-scope")
    assert exc_info.value.reason == "vault_decrypt_failed"

    with pytest.raises(VaultError):
        _vault(tmp_path, kek=b"x" * 32).open(ref, scope=SCOPE)

    with pytest.raises(VaultError) as exc_info:
        _vault(tmp_path, key_id="other-key").open(ref, scope=SCOPE)
    assert exc_info.value.reason == "vault_key_mismatch"

    path = next(tmp_path.iterdir())
    record = json.loads(path.read_text(encoding="utf-8"))
    record["ciphertext"] = base64.b64encode(b"tampered").decode("ascii")
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(VaultError) as exc_info:
        vault.open(ref, scope=SCOPE)
    assert exc_info.value.reason == "vault_decrypt_failed"


def test_delete_missing_and_invalid_refs(tmp_path) -> None:
    vault = _vault(tmp_path)
    ref = vault.seal(b"x", scope=SCOPE)
    vault.delete(ref)
    vault.delete(ref)
    with pytest.raises(VaultNotFoundError):
        vault.open(ref, scope=SCOPE)

    with pytest.raises(VaultError) as exc_info:
        vault.open("vault://local_dev/../../etc/passwd", scope=SCOPE)
    assert exc_info.value.reason == "vault_invalid_ref"

    with pytest.raises(VaultUnavailableError):
        LocalDevVault(root=tmp_path, kek=b"short", key_id="k")


def test_get_vault_fails_closed_for_unsupported_provider_or_bad_key(
    tmp_path, monkeypatch
) -> None:
    unsupported = SimpleNamespace(
        vault_provider="aws_kms",
        vault_key_id="k",
        vault_local_key="",
        vault_data_dir=str(tmp_path),
        secret_key="s",
    )
    monkeypatch.setattr(vault_module, "get_settings", lambda: unsupported)
    vault_module.get_vault.cache_clear()
    vault_module._local_kek.cache_clear()
    try:
        with pytest.raises(VaultUnavailableError) as exc_info:
            vault_module.get_vault()
        assert "vault_provider_unsupported" in exc_info.value.reason
    finally:
        vault_module.get_vault.cache_clear()
        vault_module._local_kek.cache_clear()

    bad_key = SimpleNamespace(
        vault_provider="local_dev",
        vault_key_id="k",
        vault_local_key=base64.b64encode(b"short").decode("ascii"),
        vault_data_dir=str(tmp_path),
        secret_key="s",
    )
    monkeypatch.setattr(vault_module, "get_settings", lambda: bad_key)
    try:
        with pytest.raises(VaultUnavailableError) as exc_info:
            vault_module.get_vault()
        assert exc_info.value.reason == "vault_key_invalid"
    finally:
        vault_module.get_vault.cache_clear()
        vault_module._local_kek.cache_clear()
