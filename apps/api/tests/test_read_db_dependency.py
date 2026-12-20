from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.db.session import set_user_context
from app.modules.users.router import get_read_db_for_current_user


@pytest.mark.asyncio
async def test_read_db_dependency_applies_user_rls_context() -> None:
    session = AsyncMock()
    user = SimpleNamespace(id="11111111-1111-1111-1111-111111111111")

    result = await get_read_db_for_current_user(session, user)  # type: ignore[arg-type]

    assert result is session
    session.execute.assert_awaited_once()
    statement, params = session.execute.await_args.args
    assert "app.user_id" in str(statement)
    assert params == {"uid": str(user.id)}


@pytest.mark.asyncio
async def test_set_user_context_stores_id_for_reapply() -> None:
    session = AsyncMock()
    session.info = {}

    await set_user_context(session, "22222222-2222-2222-2222-222222222222")

    assert session.info["app_user_id"] == "22222222-2222-2222-2222-222222222222"
