from unittest.mock import AsyncMock, patch

import pytest

from app.db.models import Match


class TestPurgeManagement:
    """Tests for retention management CLI hooks (F-PHASE3-03)."""

    @pytest.mark.asyncio
    async def test_purge_table_no_ttl(self) -> None:
        """_purge_table returns skipped when no TTL specified."""
        from app.modules.retention.management import _purge_table

        session = AsyncMock()
        result = await _purge_table(session, Match, None, "matches")
        assert result["skipped"] == "no ttl specified"
        assert result["deleted"] == 0
        session.execute.assert_not_awaited()
        session.commit.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_purge_table_with_ttl_deletes_rows(self) -> None:
        """_purge_table deletes rows and commits when TTL provided."""
        from app.modules.retention.management import _purge_table

        session = AsyncMock()
        mock_result = AsyncMock()
        mock_result.rowcount = 42
        session.execute.return_value = mock_result

        from datetime import datetime, timezone
        with patch(
            "app.modules.retention.management._get_ttl_date",
            return_value=datetime(2024, 1, 1, tzinfo=timezone.utc),
        ):
            result = await _purge_table(session, Match, 12, "matches")

        assert result["deleted"] == 42
        assert result["ttl_months"] == 12
        session.execute.assert_awaited_once()
        session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_purge_matches_with_ttl_12(self) -> None:
        """purge_matches deletes rows when ttl_months=12."""
        from app.modules.retention.management import purge_matches

        db = AsyncMock()
        mock_execute = AsyncMock()
        mock_execute.rowcount = 7
        db.execute.return_value = mock_execute

        result = await purge_matches(db, ttl_months=12)

        assert result["deleted"] == 7
        assert result["table"] == "matches"

    @pytest.mark.asyncio
    async def test_purge_generations_with_ttl_6(self) -> None:
        """purge_generations deletes rows when ttl_months=6."""
        from app.modules.retention.management import purge_generations

        db = AsyncMock()
        mock_execute = AsyncMock()
        mock_execute.rowcount = 3
        db.execute.return_value = mock_execute

        result = await purge_generations(db, ttl_months=6)

        assert result["deleted"] == 3
        assert result["table"] == "generations"

    @pytest.mark.asyncio
    async def test_purge_task_runs_with_ttl_3(self) -> None:
        """purge_task_runs deletes rows when ttl_months=3."""
        from app.modules.retention.management import purge_task_runs

        db = AsyncMock()
        mock_execute = AsyncMock()
        mock_execute.rowcount = 1
        db.execute.return_value = mock_execute

        result = await purge_task_runs(db, ttl_months=3)

        assert result["deleted"] == 1
        assert result["table"] == "task_runs"

    @pytest.mark.asyncio
    async def test_purge_batch_items_with_ttl_3(self) -> None:
        """purge_batch_items deletes rows when ttl_months=3."""
        from app.modules.retention.management import purge_batch_items

        db = AsyncMock()
        mock_execute = AsyncMock()
        mock_execute.rowcount = 5
        db.execute.return_value = mock_execute

        result = await purge_batch_items(db, ttl_months=3)

        assert result["deleted"] == 5
        assert result["table"] == "batch_items"

    @pytest.mark.asyncio
    async def test_purge_all_runs_all_purges(self) -> None:
        """purge_all runs all purge commands with their default TTLs."""
        from app.modules.retention.management import purge_all

        db = AsyncMock()

        # db.execute returns .rowcount for each table
        mock_execute_1 = AsyncMock(rowcount=2)  # purge_matches (ttl=12)
        mock_execute_2 = AsyncMock(rowcount=1)  # purge_generations (ttl=6)
        mock_execute_3 = AsyncMock(rowcount=0)  # purge_task_runs (ttl=3)
        mock_execute_4 = AsyncMock(rowcount=3)  # purge_batch_items (ttl=3)
        db.execute.side_effect = [mock_execute_1, mock_execute_2, mock_execute_3, mock_execute_4]

        result = await purge_all(db)

        # result keys match PURGE_COMMANDS dict keys
        assert result["purge_matches"]["deleted"] == 2
        assert result["purge_generations"]["deleted"] == 1
        assert result["purge_task_runs"]["deleted"] == 0
        assert result["purge_batch_items"]["deleted"] == 3
        # purge_all calls commit for each table
        assert db.commit.call_count == 4
