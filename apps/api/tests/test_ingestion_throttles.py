from unittest.mock import AsyncMock

import pytest

from app.modules.ingestion import service
from app.modules.ingestion.dto import JobDTO


class FakeAdapter:
    async def fetch(self):
        for index in range(5):
            yield JobDTO(
                title=f"Job {index}",
                description="Description",
                apply_url=f"https://example.com/{index}",
                canonical_url=f"https://example.com/{index}",
                external_id=str(index),
            )


@pytest.mark.asyncio
async def test_max_items_per_sync_caps_collection() -> None:
    dtos = await service._collect_dtos(FakeAdapter(), {"max_items_per_sync": 3})
    assert [dto.external_id for dto in dtos] == ["0", "1", "2"]


@pytest.mark.asyncio
async def test_rate_limit_sleeps_between_items(monkeypatch: pytest.MonkeyPatch) -> None:
    sleep = AsyncMock()
    monkeypatch.setattr(service.asyncio, "sleep", sleep)

    await service._collect_dtos(
        FakeAdapter(),
        {"max_items_per_sync": 3, "rate_limit_per_minute": 120},
    )

    assert sleep.await_count == 2
    assert all(call.args == (0.5,) for call in sleep.await_args_list)


@pytest.mark.asyncio
async def test_invalid_config_falls_back_to_safe_bounds() -> None:
    dtos = await service._collect_dtos(
        FakeAdapter(),
        {"max_items_per_sync": -1, "rate_limit_per_minute": "fast"},
    )
    assert len(dtos) == 5
