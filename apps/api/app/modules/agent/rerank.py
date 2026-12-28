"""Optional LLM rerank over deterministic evaluations (F-AGT-01 tail).

The LLM may only re-order and annotate candidates the deterministic scorer
already evaluated; its output is re-validated by the same evidence
validator in the agent loop, and anything unusable falls back to the
deterministic order. Bounded to the top candidates (<= 10 per call).
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
from app.integrations.llm import LLMUnavailableError, chat_model_for, chat_provider, llm_enabled

logger = logging.getLogger(__name__)

RERANK_PROMPT_VERSION = "agent-rerank-llm-v1"
MAX_RERANK_CANDIDATES = 10

_SYSTEM = (
    "You rerank job candidates for a job seeker. Respond with a single JSON "
    "object only: {\"ranked\": [{\"job_id\": \"...\", \"llm_score\": 0-100, "
    "\"note\": \"brief reason\"}]}. You may only rank job_ids from the "
    "provided list. Never invent jobs, skills, employers, or metrics."
)


def _candidate_lines(evaluations: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in evaluations:
        lines.append(
            f"- job_id={item['job_id']} score={item['score']} "
            f"missing={','.join(item.get('missing_skills') or []) or 'none'} "
            f"summary={str(item.get('summary') or '')[:160]}"
        )
    return "\n".join(lines)


async def llm_rerank(
    evaluations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Return (possibly reordered evaluations, usage info or None).

    Scores are blended 70% deterministic / 30% LLM for ranked items; the
    caller re-sorts and re-validates evidence before persisting.
    """
    settings = get_settings()
    if not llm_enabled() or not settings.feature_llm_agent or not evaluations:
        return evaluations, None

    candidates = evaluations[:MAX_RERANK_CANDIDATES]
    try:
        provider = chat_provider()
        result = await provider.chat_json(
            system=_SYSTEM,
            user="Rank these candidates:\n" + _candidate_lines(candidates),
            model=chat_model_for(provider.name),
            temperature=0.0,
        )
        payload = result.json()
        ranked = payload.get("ranked") if isinstance(payload, dict) else None
        if not isinstance(ranked, list):
            raise ValueError("LLM rerank response missing ranked list.")
    except (LLMUnavailableError, ValueError) as exc:
        logger.info("LLM rerank fell back to deterministic order: %s", exc)
        return evaluations, None

    by_id = {str(item["job_id"]): item for item in candidates}
    order: list[str] = []
    for entry in ranked:
        if not isinstance(entry, dict):
            continue
        job_id = str(entry.get("job_id") or "")
        if job_id in by_id:
            raw_score = entry.get("llm_score")
            if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool):
                llm_score = max(0.0, min(100.0, float(raw_score)))
                item = by_id[job_id]
                item["llm_score"] = round(llm_score, 2)
                item["score"] = round(0.7 * float(item["score"]) + 0.3 * llm_score, 2)
            note = entry.get("note")
            if isinstance(note, str) and note.strip():
                by_id[job_id]["llm_note"] = note.strip()[:300]
            order.append(job_id)

    if not order:
        return evaluations, None

    reordered = [by_id[job_id] for job_id in order]
    reordered.extend(item for item in evaluations if str(item["job_id"]) not in order)
    reordered.sort(key=lambda item: float(item["score"]), reverse=True)
    usage = {
        "model": result.model,
        "provider": result.provider,
        "prompt_version": RERANK_PROMPT_VERSION,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "ranked": order,
    }
    return reordered, usage
