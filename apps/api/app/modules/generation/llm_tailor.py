"""Optional LLM summary rewrite for tailored resumes (F-GEN-01 tail).

Only ``headline``/``summary`` prose is rewritten; skills, experience,
education, and every other factual field always come from the
deterministic tailor. The rewritten output still passes through
``validate_tailored`` (fail-closed), so an ungrounded rewrite can never
ship — worst case it fails validation and the caller retries/falls back.
Enabled when a key is configured and FEATURE_LLM_PARSE is on.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
from app.integrations.llm import LLMUnavailableError, chat_model_for, chat_provider, llm_enabled
from app.integrations.llm.base import LLMResult

logger = logging.getLogger(__name__)

TAILOR_PROMPT_VERSION = "tailor-llm-summary-v1"

_SYSTEM = (
    "You rewrite resume headline/summary prose for a specific job. Respond "
    "with a single JSON object only: {\"headline\": \"...\", \"summary\": "
    "\"...\"}. Use only facts present in the provided material. Never "
    "invent employers, titles, dates, degrees, skills, or metrics. Keep "
    "the summary under 120 words; keep the headline under 12 words."
)


def _facts_block(master: dict[str, Any]) -> str:
    raw_contact = master.get("contact")
    contact: dict[str, Any] = raw_contact if isinstance(raw_contact, dict) else {}
    lines = [
        f"Name: {contact.get('name') or ''}",
        f"Headline: {master.get('headline') or ''}",
        f"Summary: {master.get('summary') or ''}",
        f"Skills: {', '.join(str(s) for s in (master.get('skills') or []))}",
    ]
    for exp in master.get("experience") or []:
        if isinstance(exp, dict):
            lines.append(
                f"- {exp.get('title') or ''} at {exp.get('company') or ''} "
                f"({exp.get('start') or ''} to {exp.get('end') or ''})"
            )
            for bullet in (exp.get("bullets") or [])[:3]:
                lines.append(f"  - {bullet}")
    return "\n".join(lines)


async def llm_rewrite_summary(
    master: dict[str, Any],
    tailored: dict[str, Any],
    *,
    job_title: str,
    job_description: str,
) -> tuple[dict[str, Any], LLMResult | None]:
    """Return (tailored possibly rewritten, result). Never mutates input."""
    settings = get_settings()
    if not llm_enabled() or not settings.feature_llm_parse:
        return tailored, None
    user = (
        f"Job title: {job_title}\nJob description:\n{job_description[:3000]}\n\n"
        f"Candidate facts:\n{_facts_block(master)}\n\n"
        f"Current tailored headline: {tailored.get('headline') or ''}\n"
        f"Current tailored summary: {tailored.get('summary') or ''}"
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
        if not isinstance(payload, dict):
            raise ValueError("LLM tailor response is not a JSON object.")
    except (LLMUnavailableError, ValueError) as exc:
        logger.info("LLM summary rewrite fell back to deterministic: %s", exc)
        return tailored, None

    rewritten = dict(tailored)
    headline = payload.get("headline")
    summary = payload.get("summary")
    if isinstance(headline, str) and headline.strip() and len(headline.strip()) <= 200:
        rewritten["headline"] = headline.strip()
    if isinstance(summary, str) and summary.strip() and len(summary.strip()) <= 2000:
        rewritten["summary"] = summary.strip()
    return rewritten, result
