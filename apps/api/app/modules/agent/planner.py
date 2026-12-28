"""Optional LLM search planner for the matching agent (F-AGT-01 tail).

The planner sees only confirmed facts + profile preferences and may emit a
bounded plan: extra search terms, a fetch limit within SEARCH_FETCH_LIMIT,
and a sort preference. Hard filters (remote/country) always come from the
stored profile in SQL (``search_jobs_tool``) — the LLM can never widen or
override them — and every job_id downstream is still validated by the
evidence validator. Falls back to the deterministic plan on any failure.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
from app.integrations.llm import LLMUnavailableError, chat_model_for, chat_provider, llm_enabled

logger = logging.getLogger(__name__)

PLAN_PROMPT_VERSION = "agent-plan-llm-v1"
MAX_PLAN_TERMS = 8
MAX_PLAN_FETCH = 200
SORT_OPTIONS = {"recent", "score"}

_SYSTEM = (
    "You plan a job search. Respond with a single JSON object only: "
    "{\"terms\": [\"search words\"], \"fetch_limit\": 50-200, "
    "\"sort\": \"recent\"|\"score\", \"reason\": \"brief\"}. Terms must come "
    "from the candidate facts/preferences provided. Never invent skills, "
    "employers, or locations; never request filters that override the "
    "candidate's stored remote/country preferences."
)


def deterministic_plan(profile: Any, *, limit: int) -> dict[str, Any]:
    remote = getattr(profile.remote_pref, "value", profile.remote_pref)
    return {
        "terms": [],
        "fetch_limit": 200,
        "sort": "score",
        "reason": "deterministic profile filters",
        "remote_pref": str(remote),
        "country": profile.country,
        "candidate_limit": int(limit),
    }


def _fact_lines(facts: list[Any]) -> str:
    lines: list[str] = []
    for fact in facts[:40]:
        value = fact.value
        text = value if isinstance(value, str) else str(value)
        lines.append(f"- {fact.fact_key}: {text[:120]}")
    return "\n".join(lines) or "(no confirmed facts)"


def validate_plan(payload: Any, *, profile: Any, limit: int) -> dict[str, Any]:
    """Clamp/validate an LLM plan payload into a safe executable plan."""
    base = deterministic_plan(profile, limit=limit)
    if not isinstance(payload, dict):
        return base

    terms_raw = payload.get("terms")
    terms: list[str] = []
    if isinstance(terms_raw, list):
        for term in terms_raw:
            if isinstance(term, str) and term.strip():
                terms.append(term.strip()[:60])
            if len(terms) >= MAX_PLAN_TERMS:
                break

    fetch_raw = payload.get("fetch_limit")
    fetch_limit = 200
    if isinstance(fetch_raw, (int, float)) and not isinstance(fetch_raw, bool):
        fetch_limit = max(50, min(MAX_PLAN_FETCH, int(fetch_raw)))

    sort_raw = payload.get("sort")
    sort = sort_raw if isinstance(sort_raw, str) and sort_raw in SORT_OPTIONS else "score"

    reason_raw = payload.get("reason")
    reason = reason_raw.strip()[:300] if isinstance(reason_raw, str) else ""

    return {
        **base,
        "terms": terms,
        "fetch_limit": fetch_limit,
        "sort": sort,
        "reason": reason or base["reason"],
    }


async def llm_plan_search(
    *,
    profile: Any,
    facts: list[Any],
    limit: int,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Return (validated plan, usage info or None)."""
    settings = get_settings()
    if not llm_enabled() or not settings.feature_llm_agent:
        return deterministic_plan(profile, limit=limit), None

    remote = getattr(profile.remote_pref, "value", profile.remote_pref)
    user = (
        f"Remote preference: {remote}\nCountry: {profile.country or ''}\n"
        f"Candidate limit: {limit}\nConfirmed facts:\n{_fact_lines(facts)}"
    )
    try:
        provider = chat_provider()
        result = await provider.chat_json(
            system=_SYSTEM,
            user=user,
            model=chat_model_for(provider.name),
            temperature=0.0,
        )
        payload = result.json()
    except (LLMUnavailableError, ValueError) as exc:
        logger.info("LLM planner fell back to deterministic plan: %s", exc)
        return deterministic_plan(profile, limit=limit), None

    plan = validate_plan(payload, profile=profile, limit=limit)
    usage = {
        "model": result.model,
        "provider": result.provider,
        "prompt_version": PLAN_PROMPT_VERSION,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "terms": plan["terms"],
        "fetch_limit": plan["fetch_limit"],
        "sort": plan["sort"],
    }
    return plan, usage
