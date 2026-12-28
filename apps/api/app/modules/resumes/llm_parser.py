"""LLM structured resume extraction with deterministic merge (F-RES-02).

Rule: the LLM output is merged *under* the deterministic parse — contact
fields the regexes already found are never overwritten, empty sections are
filled from the LLM, and anything unusable falls back to the deterministic
parse wholesale. The fact store + profile sync downstream are unchanged.
Enabled when an API key is configured and FEATURE_LLM_PARSE is on.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
from app.integrations.llm import LLMUnavailableError, chat_model_for, chat_provider, llm_enabled
from app.integrations.llm.base import LLMResult

logger = logging.getLogger(__name__)

PARSE_PROMPT_VERSION = "resume-parse-llm-v1"

_SYSTEM = (
    "You extract structured data from resumes. Respond with a single JSON "
    "object only, no prose. Use empty strings/lists for unknown fields. "
    "Never invent employers, titles, dates, degrees, or metrics that are "
    "not present in the resume text. Dates must be normalized to YYYY-MM."
)

_USER_TEMPLATE = """Extract this resume into JSON with exactly these keys:
{"contact": {"name": "", "email": "", "phone": "", "location": "", "links": {}},
 "headline": "", "summary": "", "skills": [],
 "experience": [{"company": "", "title": "", "dates": "", "location": "",
                 "bullets": [], "technologies": []}],
 "education": [{"institution": "", "degree": "", "field": "", "dates": ""}],
 "projects": [{"name": "", "description": "", "technologies": []}],
 "certifications": [], "languages": []}

Resume text:
---
{text}
---"""


def _merge_contact(deterministic: dict[str, Any], llm_contact: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for field in ("name", "email", "phone", "location"):
        det_value = deterministic.get(field)
        llm_value = llm_contact.get(field)
        if isinstance(det_value, str) and det_value.strip():
            merged[field] = det_value
        elif isinstance(llm_value, str):
            merged[field] = llm_value.strip()
        else:
            merged[field] = ""
    raw_det_links = deterministic.get("links")
    det_links: dict[str, Any] = raw_det_links if isinstance(raw_det_links, dict) else {}
    raw_llm_links = llm_contact.get("links")
    llm_links: dict[str, Any] = raw_llm_links if isinstance(raw_llm_links, dict) else {}
    merged_links: dict[str, Any] = {}
    for source in (llm_links, det_links):
        for key, value in source.items():
            if isinstance(value, str) and value.strip():
                merged_links[str(key)] = value.strip()
    merged["links"] = merged_links
    return merged


def merge_parsed(deterministic: dict[str, Any], llm: dict[str, Any]) -> dict[str, Any]:
    """Fill empty deterministic sections from LLM output; keep det contact."""
    merged: dict[str, Any] = dict(deterministic)

    raw_det_contact = deterministic.get("contact")
    det_contact: dict[str, Any] = raw_det_contact if isinstance(raw_det_contact, dict) else {}
    raw_llm_contact = llm.get("contact")
    llm_contact: dict[str, Any] = raw_llm_contact if isinstance(raw_llm_contact, dict) else {}
    merged["contact"] = _merge_contact(det_contact, llm_contact)

    for field in ("headline", "summary"):
        det_value = deterministic.get(field)
        llm_value = llm.get(field)
        if not (isinstance(det_value, str) and det_value.strip()) and isinstance(llm_value, str):
            merged[field] = llm_value.strip()

    for field in ("skills", "experience", "education", "projects", "certifications", "languages"):
        det_value = deterministic.get(field)
        llm_value = llm.get(field)
        if not det_value and isinstance(llm_value, list) and llm_value:
            merged[field] = llm_value

    confidence = (
        dict(deterministic.get("confidence") or {})
        if isinstance(deterministic.get("confidence"), dict)
        else {}
    )
    confidence["parser"] = PARSE_PROMPT_VERSION
    merged["confidence"] = confidence
    return merged


async def llm_parse_resume(
    text: str, deterministic: dict[str, Any]
) -> tuple[dict[str, Any], LLMResult | None]:
    """Return (merged_parsed, result). Falls back to deterministic on error."""
    settings = get_settings()
    if not llm_enabled() or not settings.feature_llm_parse:
        return deterministic, None
    try:
        provider = chat_provider()
        result = await provider.chat_json(
            system=_SYSTEM,
            user=_USER_TEMPLATE.format(text=text[:12000]),
            model=chat_model_for(provider.name),
            temperature=0.0,
        )
        payload = result.json()
        if not isinstance(payload, dict):
            raise ValueError("LLM parse response is not a JSON object.")
    except (LLMUnavailableError, ValueError) as exc:
        logger.info("LLM resume parse fell back to deterministic: %s", exc)
        return deterministic, None
    return merge_parsed(deterministic, payload), result
