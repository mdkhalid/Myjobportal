from datetime import datetime, timezone

from app.modules.retention.archive import (
    ARCHIVE_TABLES,
    _delete_sql,
    _insert_sql,
    _retention_deadline,
)


def test_archive_insert_uses_minimal_archive_shape() -> None:
    sql = str(_insert_sql(ARCHIVE_TABLES["matches"]))
    assert "INSERT INTO archive.matches" in sql
    assert "status::text" in sql
    assert "missing_skills::jsonb" in sql
    assert "ON CONFLICT (id) DO NOTHING" in sql


def test_live_delete_requires_archived_copy() -> None:
    sql = str(_delete_sql(ARCHIVE_TABLES["batch_items"]))
    assert "DELETE FROM batch_items AS live" in sql
    assert "EXISTS (SELECT 1 FROM archive.batch_items" in sql


def test_retention_deadline_supports_unlimited_retention() -> None:
    bounded = _retention_deadline(30)
    assert bounded > datetime.now(timezone.utc)
    assert _retention_deadline(0).year == 9999
