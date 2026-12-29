import pytest

from app.integrations.llm.base import LLMResult
from app.modules.career.service import _enrich_with_llm, build_roadmap


def test_build_roadmap_prioritizes_and_explains() -> None:
    roadmap = build_roadmap(
        [("kubernetes", 8), ("kafka", 4), ("rust", 2)], matches_considered=20
    )

    assert [item.skill for item in roadmap.items] == ["kubernetes", "kafka", "rust"]
    assert [item.priority for item in roadmap.items] == [1, 2, 3]
    assert roadmap.items[0].share == pytest.approx(8 / 14, abs=1e-3)
    assert roadmap.total_gap_mentions == 14
    assert roadmap.matches_considered == 20
    assert "8 of your top 20 matches" in roadmap.items[0].why
    assert all(item.actions for item in roadmap.items)
    assert roadmap.generated_by.startswith("skill-roadmap-v1")


def test_build_roadmap_empty_gaps() -> None:
    roadmap = build_roadmap([], matches_considered=0)
    assert roadmap.items == []
    assert roadmap.total_gap_mentions == 0


class _FakeProvider:
    name = "fake"

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    async def chat_json(self, *, system: str, user: str, model: str, temperature: float = 0.0):
        import json

        return LLMResult(json.dumps(self._payload), model=model, provider="fake")

    async def embed(self, texts, *, model: str):  # pragma: no cover - unused
        return [[0.0] for _ in texts]


@pytest.mark.asyncio
async def test_llm_enrichment_rewrites_actions_only(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.career import service as career_service

    monkeypatch.setattr(career_service, "logger", career_service.logger)
    base = build_roadmap([("kubernetes", 5), ("kafka", 3)], matches_considered=10)

    import app.integrations.llm.gateway as gateway

    monkeypatch.setattr(gateway, "llm_enabled", lambda: True)
    monkeypatch.setattr(
        gateway,
        "chat_provider",
        lambda: _FakeProvider(
            {
                "actions": {
                    "kubernetes": ["Run a local k8s lab", "Deploy a sample app"],
                    "invented_skill": ["should be ignored"],
                }
            }
        ),
    )
    # _enrich_with_llm imports llm_enabled/chat_provider from the package
    # root, which re-exports the gateway functions; patch those too.
    import app.integrations.llm as llm_pkg

    monkeypatch.setattr(llm_pkg, "llm_enabled", lambda: True)
    monkeypatch.setattr(
        llm_pkg,
        "chat_provider",
        lambda: _FakeProvider(
            {
                "actions": {
                    "kubernetes": ["Run a local k8s lab", "Deploy a sample app"],
                    "invented_skill": ["should be ignored"],
                }
            }
        ),
    )

    enriched = await _enrich_with_llm(base)
    skills = [item.skill for item in enriched.items]
    assert skills == ["kubernetes", "kafka"]  # order/names immutable
    assert enriched.items[0].actions == ["Run a local k8s lab", "Deploy a sample app"]
    assert enriched.items[1].actions == base.items[1].actions  # untouched fallback
    assert "fake" in enriched.generated_by
