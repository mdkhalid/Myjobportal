from __future__ import annotations

from typing import Any


def find_evidence(terms: list[str], *, title: str, description: str) -> dict[str, Any] | None:
    """Return the first exact span for any term in title, then description."""
    for field, text in (("title", title), ("description", description)):
        lowered = text.lower()
        for term in terms:
            needle = term.strip().lower()
            if not needle:
                continue
            start = lowered.find(needle)
            if start >= 0:
                end = start + len(needle)
                return {
                    "field": field,
                    "start": start,
                    "end": end,
                    "quote": text[start:end],
                }
    return None


def validate_evaluation(
    *,
    title: str,
    description: str,
    evaluation: dict[str, Any],
    confirmed_fact_ids: set[str],
    allowed_job_ids: set[str],
) -> list[str]:
    """Validate one MatchEvaluation's evidence. Returns violation messages."""
    violations: list[str] = []
    if str(evaluation.get("job_id")) not in allowed_job_ids:
        violations.append("job_id was not returned by search_jobs")

    for section in ("strengths", "gaps"):
        entries = evaluation.get(section)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                violations.append(f"{section} entry is not an object")
                continue
            fact_id = entry.get("resume_fact_id")
            if fact_id is not None and str(fact_id) not in confirmed_fact_ids:
                violations.append("resume_fact_id is not a confirmed fact for this user")
            evidence = entry.get("job_evidence")
            if evidence is None:
                continue
            if not isinstance(evidence, dict):
                violations.append("job_evidence is not an object")
                continue
            field = evidence.get("field")
            if field not in ("title", "description"):
                violations.append("job_evidence field must be title or description")
                continue
            text = title if field == "title" else description
            start_raw = evidence.get("start")
            end_raw = evidence.get("end")
            if (
                not isinstance(start_raw, int)
                or isinstance(start_raw, bool)
                or not isinstance(end_raw, int)
                or isinstance(end_raw, bool)
            ):
                violations.append("job_evidence offsets must be integers")
                continue
            start = start_raw
            end = end_raw
            if start < 0 or end > len(text) or end <= start:
                violations.append("job_evidence offsets out of range")
                continue
            if text[start:end] != evidence.get("quote"):
                violations.append("job_evidence quote does not match stored text at offsets")
    return violations
