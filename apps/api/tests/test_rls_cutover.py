import pytest

from app.core.config import get_settings
from app.db import session as session_module


def _restore(monkeypatch: pytest.MonkeyPatch, settings) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(session_module, "_settings", settings)


def test_write_dsn_prefers_pgbouncer_then_app_then_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "pgbouncer_dsn", "postgresql+asyncpg://bouncer/db")
    monkeypatch.setattr(settings, "database_url_app", "postgresql+asyncpg://app/db")
    monkeypatch.setattr(settings, "database_url", "postgresql+asyncpg://owner/db")
    _restore(monkeypatch, settings)
    assert session_module.write_dsn() == "postgresql+asyncpg://bouncer/db"

    monkeypatch.setattr(settings, "pgbouncer_dsn", None)
    assert session_module.write_dsn() == "postgresql+asyncpg://app/db"

    monkeypatch.setattr(settings, "database_url_app", None)
    assert session_module.write_dsn() == "postgresql+asyncpg://owner/db"


def test_read_dsn_prefers_replica_then_write(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "database_url_read", "postgresql+asyncpg://replica/db")
    monkeypatch.setattr(settings, "database_url_app", "postgresql+asyncpg://app/db")
    monkeypatch.setattr(settings, "pgbouncer_dsn", None)
    _restore(monkeypatch, settings)
    assert session_module.read_dsn() == "postgresql+asyncpg://replica/db"

    monkeypatch.setattr(settings, "database_url_read", None)
    assert session_module.read_dsn() == "postgresql+asyncpg://app/db"
