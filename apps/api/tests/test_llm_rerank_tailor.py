import pytest

from app.integrations.llm.base import LLMResult
from app.modules.agent import rerank as rerank_module
from app.modules.generation.llm_tailor import llm_rewrite_summary


class _FakeProvider:
    name = "fake"

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    async def chat_json(self, *, system: str, user: str, model: str, temperature: float = 0.0):
        import json

        return LLMResult(
            json.dumps(self._payload),
            model=model,
            provider="fake",
            tokens_in=10,
            tokens_out=5,
        )

    async def embed(self, texts, *, model: str):  # pragma: no cover - unused
        return [[0.0] for _ in texts]


def _evaluations() -> list[dict]:
    return [
        {"job_id": "j1", "score": 80.0, "missing_skills": [], "summary": "strong"},
        {"job_id": "j2", "score": 60.0, "missing_skills": ["kafka"], "summary": "ok"},
    ]


def _enable_llm(monkeypatch: pytest.MonkeyPatch, provider: _FakeProvider) -> None:
    monkeypatch.setattr(rerank_module, "llm_enabled", lambda: True)
    monkeypatch.setattr(rerank_module, "chat_provider", lambda: provider)


@pytest.mark.asyncio
async def test_rerank_blends_scores_and_reorders(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_llm(
        monkeypatch,
        _FakeProvider(
            {
                "ranked": [
                    {"job_id": "j2", "llm_score": 90, "note": "better fit"},
                    {"job_id": "j1", "llm_score": 70},
                    {"job_id": "unknown-job", "llm_score": 100},
                ]
            }
        ),
    )
    reordered, usage = await rerank_module.llm_rerank(_evaluations())

    assert usage is not None
    assert usage["ranked"] == ["j2", "j1"]
    by_id = {item["job_id"]: item for item in reordered}
    assert by_id["j1"]["llm_score"] == 70.0
    assert by_id["j1"]["score"] == pytest.approx(0.7 * 80 + 0.3 * 70)
    assert by_id["j2"]["llm_note"] == "better fit"
    assert reordered[0]["job_id"] == "j1"


@pytest.mark.asyncio
async def test_rerank_falls_back_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rerank_module, "llm_enabled", lambda: False)
    evaluations = _evaluations()
    reordered, usage = await rerank_module.llm_rerank(evaluations)
    assert reordered is evaluations
    assert usage is None


@pytest.mark.asyncio
async def test_tailor_rewrites_only_prose(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.generation import llm_tailor

    monkeypatch.setattr(llm_tailor, "llm_enabled", lambda: True)
    monkeypatch.setattr(
        llm_tailor,
        "chat_provider",
        lambda: _FakeProvider(
            {
                "headline": "Senior Python Engineer",
                "summary": "Python engineer focused on API platforms.",
                "skills": ["INVENTED"],
                "experience": [{"company": "FakeCorp"}],
            }
        ),
    )
    master = {
        "contact": {"name": "Ada"},
        "headline": "Engineer",
        "summary": "Builds APIs.",
        "skills": ["python"],
        "experience": [{"title": "Dev", "company": "Acme", "bullets": ["Shipped X"]}],
    }
    tailored = {
        "headline": "Engineer",
        "summary": "Builds APIs.",
        "skills": ["python"],
        "experience": [{"title": "Dev", "company": "Acme", "bullets": ["Shipped X"]}],
    }

    rewritten, result = await llm_rewrite_summary(
        master, tailored, job_title="Backend Engineer", job_description="Python APIs."
    )

    assert result is not None
    assert rewritten["headline"] == "Senior Python Engineer"
    assert rewritten["summary"] == "Python engineer focused on API platforms."
    # Factual fields untouched even though the LLM tried to change them.
    assert rewritten["skills"] == ["python"]
    assert rewritten["experience"][0]["company"] == "Acme"
