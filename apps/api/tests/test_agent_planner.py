from types import SimpleNamespace

import pytest

from app.integrations.llm.base import LLMResult
from app.modules.agent import planner as planner_module
from app.modules.agent.planner import deterministic_plan, llm_plan_search, validate_plan
from app.modules.agent.tools import rank_jobs_by_terms


def _profile() -> SimpleNamespace:
    return SimpleNamespace(
        remote_pref=SimpleNamespace(value="remote"), country="IN"
    )


def _fact(key: str, value: object) -> SimpleNamespace:
    return SimpleNamespace(fact_key=key, value=value)


class _FakeProvider:
    name = "fake"

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    async def chat_json(self, *, system: str, user: str, model: str, temperature: float = 0.0):
        import json

        return LLMResult(
            json.dumps(self._payload), model=model, provider="fake", tokens_in=5, tokens_out=3
        )

    async def embed(self, texts, *, model: str):  # pragma: no cover - unused
        return [[0.0] for _ in texts]


def test_validate_plan_clamps_and_preserves_hard_filters() -> None:
    plan = validate_plan(
        {
            "terms": [" python ", "", "fastapi", 42, "x" * 100],
            "fetch_limit": 99999,
            "sort": "banana",
            "reason": "focus",
            "remote_pref": "onsite",
            "country": "US",
        },
        profile=_profile(),
        limit=40,
    )

    # Hard filters always come from the profile, never the LLM payload.
    assert plan["remote_pref"] == "remote"
    assert plan["country"] == "IN"
    assert plan["fetch_limit"] == 200
    assert plan["sort"] == "score"
    assert plan["terms"] == ["python", "fastapi", "x" * 60]
    assert plan["candidate_limit"] == 40


def test_validate_plan_bounds_terms_and_fetch() -> None:
    plan = validate_plan(
        {"terms": [f"t{i}" for i in range(20)], "fetch_limit": 1},
        profile=_profile(),
        limit=10,
    )
    assert len(plan["terms"]) == 8
    assert plan["fetch_limit"] == 50


def test_deterministic_plan_defaults() -> None:
    plan = deterministic_plan(_profile(), limit=25)
    assert plan["terms"] == []
    assert plan["fetch_limit"] == 200
    assert plan["sort"] == "score"


@pytest.mark.asyncio
async def test_llm_plan_search_uses_validated_llm_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(planner_module, "llm_enabled", lambda: True)
    monkeypatch.setattr(
        planner_module,
        "chat_provider",
        lambda: _FakeProvider(
            {
                "terms": ["python", "apis"],
                "fetch_limit": 60,
                "sort": "recent",
                "reason": "backend focus",
                "country": "US",
            }
        ),
    )
    plan, usage = await llm_plan_search(
        profile=_profile(), facts=[_fact("skill.python", "Python")], limit=40
    )
    assert plan["terms"] == ["python", "apis"]
    assert plan["fetch_limit"] == 60
    assert plan["sort"] == "recent"
    assert plan["country"] == "IN"  # hard filter preserved
    assert usage is not None
    assert usage["prompt_version"] == "agent-plan-llm-v1"


@pytest.mark.asyncio
async def test_llm_plan_search_falls_back_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(planner_module, "llm_enabled", lambda: False)
    plan, usage = await llm_plan_search(profile=_profile(), facts=[], limit=40)
    assert usage is None
    assert plan["terms"] == []


def test_rank_jobs_by_terms_orders_and_is_stable() -> None:
    def job(title: str, description: str) -> SimpleNamespace:
        return SimpleNamespace(title=title, description=description, tags=[], skills=[])

    jobs = [
        job("Python Engineer", "APIs and services"),
        job("Designer", "figma work"),
        job("Backend Lead", "Python APIs at scale"),
    ]
    ranked = rank_jobs_by_terms(jobs, ["python", "apis"])  # type: ignore[arg-type]
    titles = [item.title for item in ranked]
    assert titles.index("Backend Lead") < titles.index("Designer")
    assert titles.index("Python Engineer") < titles.index("Designer")
    assert rank_jobs_by_terms(jobs, []) == jobs
