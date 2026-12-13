"""Portal adapter protocol and deterministic canonical field mapping.

Filling order (AGENT.md §4.3): canonical facts first, answer bank second,
never guessed. Unknown required fields are reported so the caller can hand
off to the user. The browser-driving implementation (detect/authenticate/
apply against a live page) lands with the browser worker slice; the dry-run
adapter here fills against the canonical field schema only and never submits.
"""

from __future__ import annotations

from typing import Any, Protocol

from app.modules.portals.service import normalize_domain

REQUIRED_FIELDS = ("full_name", "email", "phone", "location")

FIELD_QUESTIONS: dict[str, str] = {
    "full_name": "What is your full name?",
    "email": "What is your email address?",
    "phone": "What is your phone number?",
    "location": "Where are you located?",
    "work_authorization": "Are you authorized to work in this country?",
}

_FACT_TO_FIELD: dict[str, str] = {
    "contact.name": "full_name",
    "contact.email": "email",
    "contact.phone": "phone",
    "contact.location": "location",
    "contact.country": "country",
    "links.linkedin": "linkedin",
    "links.github": "github",
    "links.portfolio": "portfolio",
    "headline": "headline",
    "summary": "summary",
}


class PortalAdapterProtocol(Protocol):
    domain: str
    version: str
    capabilities: set[str]

    def detect(self, url: str) -> bool: ...


def canonical_fields_from_facts(
    facts: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Map confirmed facts (fact_key/value dicts) to canonical form fields.

    Returns (fields, unknown_required) where each field entry records its
    provenance: {"value": ..., "source": "fact:contact.email"}.
    """
    fields: dict[str, dict[str, Any]] = {}
    skills: list[str] = []
    authorization: list[str] = []

    for fact in facts:
        key = str(fact.get("fact_key") or "")
        value = fact.get("value")
        if key in _FACT_TO_FIELD and value not in (None, ""):
            fields[_FACT_TO_FIELD[key]] = {"value": value, "source": f"fact:{key}"}
        elif key.startswith("skill.") and isinstance(value, str) and value.strip():
            skills.append(value.strip())
        elif key.startswith("authorization.") and value not in (None, ""):
            authorization.append(str(value))

    if skills:
        fields["skills"] = {"value": sorted(set(skills)), "source": "fact:skill.*"}
    if authorization:
        fields["work_authorization"] = {
            "value": "; ".join(sorted(set(authorization))),
            "source": "fact:authorization.*",
        }

    unknown = [field for field in REQUIRED_FIELDS if field not in fields]
    return fields, unknown


def fill_missing_from_answers(
    fields: dict[str, dict[str, Any]],
    answers: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Second precedence level: confirmed/consented answer-bank answers."""
    merged = dict(fields)
    for field, value in answers.items():
        if field not in merged and value not in (None, ""):
            merged[field] = {"value": value, "source": "answer_bank"}
    return merged


def missing_required(fields: dict[str, dict[str, Any]]) -> list[str]:
    return [field for field in REQUIRED_FIELDS if field not in fields]


class DryRunAdapter:
    """Fill-only adapter used for dry runs; it cannot submit anything."""

    def __init__(self, domain: str, version: str = "dry-run-1") -> None:
        self.domain = normalize_domain(domain)
        self.version = version
        self.capabilities = {"apply"}

    def detect(self, url: str) -> bool:
        return normalize_domain(url) == self.domain

    def build_fields(
        self,
        facts: list[dict[str, Any]],
        answers: dict[str, Any] | None = None,
    ) -> tuple[dict[str, dict[str, Any]], list[str]]:
        fields, _ = canonical_fields_from_facts(facts)
        if answers:
            fields = fill_missing_from_answers(fields, answers)
        return fields, missing_required(fields)
