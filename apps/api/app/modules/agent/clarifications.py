"""Agent clarification requests (F-AGT-04).

Missing or conflicting facts halt the affected agent step and create a
bounded clarification request for the user instead of guessing. The user
answers through the API; the answer becomes a confirmed user-edit fact (and
mirrors the profile for profile-backed keys), so the next agent run proceeds.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import (
    AgentClarification,
    MemorySource,
    RemoteType,
    User,
    UserFact,
    UserProfile,
)
from app.modules.agent.schemas import ClarificationOut
from app.modules.memory.service import facts_from_parsed_resume, upsert_fact

MAX_CLARIFICATIONS_PER_RUN = 5
CLARIFICATION_STATUSES = {"pending", "answered", "superseded"}

FACT_KEY_PROFILE_FIELD: dict[str, str] = {
    "contact.location": "location",
    "contact.country": "country",
    "preference.remote_pref": "remote_pref",
    "preference.years_experience": "years_experience",
}

REMOTE_PREFERENCES = {"remote", "hybrid", "onsite"}


@dataclass(frozen=True)
class RequiredFactSpec:
    fact_key: str
    fact_kind: str
    question: str
    input_type: str = "text"
    options: tuple[dict[str, Any], ...] = ()


# Facts the deterministic matching agent otherwise assumes: remote preference
# drives the hard search filter and location score, country drives the hard
# search filter, and years of experience drives experience/seniority scoring.
REQUIRED_MATCHING_FACTS: tuple[RequiredFactSpec, ...] = (
    RequiredFactSpec(
        fact_key="preference.remote_pref",
        fact_kind="preference",
        question="What is your work-location preference?",
        input_type="choice",
        options=(
            {"value": "remote", "label": "Remote"},
            {"value": "hybrid", "label": "Hybrid"},
            {"value": "onsite", "label": "Onsite"},
        ),
    ),
    RequiredFactSpec(
        fact_key="contact.country",
        fact_kind="contact",
        question="Which country are you targeting for jobs? (2-letter code, e.g. IN or US)",
        input_type="text",
    ),
    RequiredFactSpec(
        fact_key="preference.years_experience",
        fact_kind="preference",
        question="How many years of relevant experience do you have?",
        input_type="number",
    ),
)


def _canonical_value(value: Any) -> str:
    if isinstance(value, str):
        return json.dumps(value.strip().casefold())
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _is_set(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def _kind_from_key(fact_key: str) -> str:
    if fact_key.startswith("contact."):
        return "contact"
    if fact_key.startswith("preference."):
        return "preference"
    if fact_key.startswith("skill."):
        return "skill"
    if fact_key.startswith("links."):
        return "link"
    for prefix, kind in (
        ("experience.", "experience"),
        ("education.", "education"),
        ("project.", "project"),
        ("projects.", "project"),
        ("certification.", "certification"),
        ("certifications.", "certification"),
        ("language.", "language"),
        ("languages.", "language"),
    ):
        if fact_key.startswith(prefix):
            return kind
    return fact_key.split(".", 1)[0] or "preference"


def _clarification_out(row: AgentClarification) -> ClarificationOut:
    return ClarificationOut(
        id=str(row.id),
        kind=row.kind,
        fact_key=row.fact_key,
        question=row.question,
        context=dict(row.context or {}),
        status=row.status,
        answer=row.answer,
        answered_at=row.answered_at.isoformat() if row.answered_at else None,
        run_id=str(row.run_id) if row.run_id else None,
        created_at=row.created_at.isoformat() if row.created_at else None,
        updated_at=row.updated_at.isoformat() if row.updated_at else None,
    )


def detect_clarification_needs(
    *, parsed: dict[str, Any] | None, facts: list[UserFact]
) -> list[dict[str, Any]]:
    """Pure deterministic detector: missing required facts and fact conflicts."""
    confirmed = {
        str(fact.fact_key): fact
        for fact in facts
        if fact.superseded_by is None and fact.confirmed_at is not None and _is_set(fact.value)
    }
    needs: list[dict[str, Any]] = []

    for spec in REQUIRED_MATCHING_FACTS:
        if spec.fact_key in confirmed:
            continue
        context: dict[str, Any] = {
            "fact_kind": spec.fact_kind,
            "reason": "missing_required_fact",
            "input": spec.input_type,
            "options": [dict(option) for option in spec.options],
        }
        profile_field = FACT_KEY_PROFILE_FIELD.get(spec.fact_key)
        if profile_field:
            context["profile_field"] = profile_field
        needs.append(
            {
                "kind": "missing_fact",
                "fact_key": spec.fact_key,
                "fact_kind": spec.fact_kind,
                "question": spec.question,
                "context": context,
            }
        )

    if isinstance(parsed, dict):
        parsed_by_key = {
            str(item["fact_key"]): item for item in facts_from_parsed_resume(parsed)
        }
        for key in sorted(parsed_by_key):
            confirmed_fact = confirmed.get(key)
            if confirmed_fact is None:
                continue
            parsed_value = parsed_by_key[key].get("value")
            if not _is_set(parsed_value):
                continue
            if _canonical_value(parsed_value) == _canonical_value(confirmed_fact.value):
                continue
            context = {
                "fact_kind": confirmed_fact.kind,
                "reason": "conflicting_fact",
                "input": "choice",
                "resume_value": parsed_value,
                "confirmed_value": confirmed_fact.value,
                "options": [
                    {"value": parsed_value, "label": "Resume value"},
                    {"value": confirmed_fact.value, "label": "Confirmed value"},
                ],
            }
            profile_field = FACT_KEY_PROFILE_FIELD.get(key)
            if profile_field:
                context["profile_field"] = profile_field
            needs.append(
                {
                    "kind": "conflicting_fact",
                    "fact_key": key,
                    "fact_kind": confirmed_fact.kind,
                    "question": (
                        f"Your resume says {parsed_value!r} for {key}, but your confirmed "
                        f"value is {confirmed_fact.value!r}. Which should I use?"
                    ),
                    "context": context,
                }
            )

    return needs[:MAX_CLARIFICATIONS_PER_RUN]


async def _resolved_conflict_keys(
    db: AsyncSession, user_id: str, conflict_needs: list[dict[str, Any]]
) -> set[str]:
    if not conflict_needs:
        return set()
    keys = [str(need["fact_key"]) for need in conflict_needs]
    rows = list(
        (
            await db.scalars(
                select(AgentClarification)
                .where(
                    AgentClarification.user_id == user_id,
                    AgentClarification.kind == "conflicting_fact",
                    AgentClarification.status == "answered",
                    AgentClarification.fact_key.in_(keys),
                )
                .order_by(AgentClarification.answered_at.desc())
            )
        ).all()
    )
    latest: dict[str, AgentClarification] = {}
    for row in rows:
        latest.setdefault(str(row.fact_key), row)
    resolved: set[str] = set()
    for need in conflict_needs:
        latest_row = latest.get(str(need["fact_key"]))
        if latest_row is None:
            continue
        context = dict(latest_row.context or {})
        raw_context = need.get("context")
        need_context: dict[str, Any] = raw_context if isinstance(raw_context, dict) else {}
        if (
            _canonical_value(latest_row.answer) == _canonical_value(context.get("confirmed_value"))
            and _canonical_value(context.get("resume_value"))
            == _canonical_value(need_context.get("resume_value"))
        ):
            resolved.add(str(need["fact_key"]))
    return resolved


async def ensure_pending_clarifications(
    db: AsyncSession,
    user: User,
    needs: list[dict[str, Any]],
    *,
    run_id: str | None = None,
) -> list[AgentClarification]:
    """Create/reuse bounded pending clarifications and supersede stale ones."""
    user_id = str(user.id)
    conflict_needs = [need for need in needs if need["kind"] == "conflicting_fact"]
    resolved = await _resolved_conflict_keys(db, user_id, conflict_needs)
    active_needs = [need for need in needs if str(need["fact_key"]) not in resolved]
    active_needs = active_needs[:MAX_CLARIFICATIONS_PER_RUN]
    active_keys = {str(need["fact_key"]) for need in active_needs}

    existing_pending = list(
        (
            await db.scalars(
                select(AgentClarification)
                .where(
                    AgentClarification.user_id == user.id,
                    AgentClarification.status == "pending",
                )
                .order_by(AgentClarification.created_at.asc())
            )
        ).all()
    )
    existing_by_key = {str(row.fact_key): row for row in existing_pending}
    for row in existing_pending:
        if str(row.fact_key) not in active_keys:
            row.status = "superseded"

    result: list[AgentClarification] = []
    for need in active_needs:
        fact_key = str(need["fact_key"])
        pending_row = existing_by_key.get(fact_key)
        if pending_row is not None:
            pending_row.kind = str(need["kind"])
            pending_row.question = str(need["question"])
            pending_row.context = dict(need["context"])
            if run_id is not None:
                pending_row.run_id = run_id
            result.append(pending_row)
            continue
        created = AgentClarification(
            id=str(uuid4()),
            user_id=str(user.id),
            run_id=run_id,
            kind=str(need["kind"]),
            fact_key=fact_key,
            question=str(need["question"]),
            context=dict(need["context"]),
            status="pending",
        )
        db.add(created)
        result.append(created)
    await db.flush()
    return result


async def list_clarifications(
    db: AsyncSession,
    user: User,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[ClarificationOut]:
    stmt = select(AgentClarification).where(AgentClarification.user_id == user.id)
    if status is not None:
        if status not in CLARIFICATION_STATUSES:
            raise ApiError(422, "VALIDATION_ERROR", f"Invalid status: {status}")
        stmt = stmt.where(AgentClarification.status == status)
    stmt = stmt.order_by(AgentClarification.created_at.asc()).limit(max(1, min(limit, 100)))
    rows = await db.scalars(stmt)
    return [_clarification_out(row) for row in rows.all()]


def _validate_answer(fact_key: str, context: dict[str, Any], answer: Any) -> Any:
    if answer is None:
        raise ApiError(422, "VALIDATION_ERROR", "An answer is required.")
    if isinstance(answer, str):
        answer = answer.strip()
        if not answer:
            raise ApiError(422, "VALIDATION_ERROR", "An answer is required.")

    profile_field = context.get("profile_field")
    if profile_field == "remote_pref":
        if not isinstance(answer, str) or answer not in REMOTE_PREFERENCES:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Answer must be one of: remote, hybrid, onsite.",
            )
    elif profile_field == "years_experience":
        if isinstance(answer, bool) or not isinstance(answer, (int, float)) or answer < 0:
            raise ApiError(
                422, "VALIDATION_ERROR", "Answer must be a non-negative number of years."
            )
        answer = float(answer)
    elif profile_field == "country":
        if not isinstance(answer, str) or len(answer) != 2 or not answer.isalpha():
            raise ApiError(
                422, "VALIDATION_ERROR", "Answer must be a 2-letter country code."
            )
        answer = answer.upper()
    elif profile_field == "location":
        if not isinstance(answer, str):
            raise ApiError(422, "VALIDATION_ERROR", "Answer must be a location string.")

    options = context.get("options")
    if isinstance(options, list) and options:
        allowed = [
            option.get("value")
            for option in options
            if isinstance(option, dict) and "value" in option
        ]
        if allowed and not any(
            _canonical_value(answer) == _canonical_value(value) for value in allowed
        ):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                f"Answer for {fact_key} must match one of the offered options.",
            )
    return answer


def _apply_profile_field(profile: UserProfile, field: str, value: Any) -> None:
    if field == "remote_pref":
        profile.remote_pref = RemoteType(str(value))
    elif field == "years_experience":
        profile.years_experience = float(value)
    elif field == "country":
        profile.country = str(value).strip().upper()
    elif field == "location":
        profile.location = str(value).strip()


async def answer_clarification(
    db: AsyncSession,
    user: User,
    clarification_id: str,
    answer: Any,
) -> ClarificationOut:
    row = await db.get(AgentClarification, clarification_id)
    if row is None or str(row.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Clarification not found.")
    if row.status != "pending":
        raise ApiError(409, "INVALID_STATE", "Clarification is no longer pending.")

    context = dict(row.context or {})
    cleaned = _validate_answer(str(row.fact_key), context, answer)
    fact_kind = str(context.get("fact_kind") or _kind_from_key(str(row.fact_key)))
    await upsert_fact(
        db,
        str(user.id),
        kind=fact_kind,
        fact_key=str(row.fact_key),
        value=cleaned,
        source=MemorySource.user_edit,
        confirm=True,
    )

    profile_field = context.get("profile_field")
    if isinstance(profile_field, str) and profile_field:
        profile = await db.get(UserProfile, user.id)
        if profile is None:
            profile = UserProfile(user_id=str(user.id))
            db.add(profile)
            await db.flush()
        _apply_profile_field(profile, profile_field, cleaned)

    row.status = "answered"
    row.answer = cleaned
    row.answered_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(row)
    return _clarification_out(row)
