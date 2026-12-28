from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import (
    ApplicationAnswer,
    MemoryEvent,
    MemorySource,
    ParseStatus,
    Resume,
    ResumeKind,
    User,
    UserFact,
    UserProfile,
)
from app.modules.memory.schemas import (
    AnswerOut,
    FactOut,
    MemoryEventOut,
    ProvenanceOut,
    SyncOut,
)

FACT_KINDS = {
    "contact",
    "experience",
    "education",
    "skill",
    "authorization",
    "preference",
    "headline",
    "summary",
    "link",
    "project",
    "certification",
    "language",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", ".", text.lower()).strip(".")
    return slug or "value"


def _clamp_confidence(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0.0, min(1.0, float(value)))
    return None


def _source_value(value: object) -> str:
    return value.value if isinstance(value, MemorySource) else str(value)


def _parse_source(source: str) -> MemorySource:
    normalized = "import" if source == "import_" else source
    try:
        return MemorySource(normalized)
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid source: {source}") from exc


def _validate_kind(kind: str) -> str:
    if kind not in FACT_KINDS:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid kind: {kind}")
    return kind


def _fact_out(fact: UserFact) -> FactOut:
    return FactOut(
        id=str(fact.id),
        kind=fact.kind,
        fact_key=fact.fact_key,
        value=fact.value,
        source=_source_value(fact.source),
        confidence=fact.confidence,
        confirmed_at=fact.confirmed_at.isoformat() if fact.confirmed_at else None,
        version=int(fact.version or 1),
        superseded_by=str(fact.superseded_by) if fact.superseded_by else None,
        last_used_at=fact.last_used_at.isoformat() if fact.last_used_at else None,
        created_at=fact.created_at.isoformat() if fact.created_at else None,
        updated_at=fact.updated_at.isoformat() if fact.updated_at else None,
    )


def _event_out(event: MemoryEvent) -> MemoryEventOut:
    return MemoryEventOut(
        id=int(event.id),
        type=event.type,
        entity=event.entity,
        entity_id=event.entity_id,
        payload=dict(event.payload or {}),
        created_at=event.created_at.isoformat() if event.created_at else None,
    )


def _record_event(
    db: AsyncSession,
    user_id: str,
    event_type: str,
    entity: str,
    entity_id: str | None,
    payload: dict[str, Any],
) -> None:
    db.add(
        MemoryEvent(
            user_id=user_id,
            type=event_type,
            entity=entity,
            entity_id=entity_id,
            payload=payload,
        )
    )


def _dedupe(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for fact in facts:
        by_key[str(fact["fact_key"])] = fact
    return list(by_key.values())


def facts_from_parsed_resume(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    """Map a parsed resume to fact inputs. Pure: no DB access, empty values skipped."""
    facts: list[dict[str, Any]] = []
    raw_confidence = parsed.get("confidence")
    confidence: dict[str, Any] = raw_confidence if isinstance(raw_confidence, dict) else {}
    overall = _clamp_confidence(confidence.get("overall"))
    exp_conf = _clamp_confidence(confidence.get("experience")) or overall
    skill_conf = _clamp_confidence(confidence.get("skills")) or overall

    raw_contact = parsed.get("contact")
    contact: dict[str, Any] = raw_contact if isinstance(raw_contact, dict) else {}
    for field in ("name", "email", "phone", "location"):
        value = contact.get(field)
        if isinstance(value, str) and value.strip():
            facts.append(
                {
                    "kind": "contact",
                    "fact_key": f"contact.{field}",
                    "value": value.strip(),
                    "confidence": overall,
                }
            )
    raw_links = contact.get("links")
    links: dict[str, Any] = raw_links if isinstance(raw_links, dict) else {}
    for label, url in links.items():
        if isinstance(url, str) and url.strip():
            facts.append(
                {
                    "kind": "link",
                    "fact_key": f"links.{_slug(str(label))}",
                    "value": url.strip(),
                    "confidence": overall,
                }
            )

    headline = parsed.get("headline")
    if isinstance(headline, str) and headline.strip():
        facts.append(
            {
                "kind": "headline",
                "fact_key": "headline",
                "value": headline.strip(),
                "confidence": overall,
            }
        )
    summary = parsed.get("summary")
    if isinstance(summary, str) and summary.strip():
        facts.append(
            {
                "kind": "summary",
                "fact_key": "summary",
                "value": summary.strip(),
                "confidence": overall,
            }
        )

    skills = parsed.get("skills")
    if isinstance(skills, list):
        for skill in skills:
            if isinstance(skill, str) and skill.strip():
                facts.append(
                    {
                        "kind": "skill",
                        "fact_key": f"skill.{_slug(skill)}",
                        "value": skill.strip(),
                        "confidence": skill_conf,
                    }
                )

    for section, kind in (
        ("experience", "experience"),
        ("education", "education"),
        ("projects", "project"),
        ("certifications", "certification"),
    ):
        entries = parsed.get(section)
        if not isinstance(entries, list):
            continue
        for index, entry in enumerate(entries):
            meaningful = (
                entry
                if isinstance(entry, dict) and any(v not in (None, "", []) for v in entry.values())
                else (isinstance(entry, str) and bool(entry.strip()))
            )
            if meaningful:
                facts.append(
                    {
                        "kind": kind,
                        "fact_key": f"{section}.{index}",
                        "value": entry,
                        "confidence": exp_conf if kind == "experience" else overall,
                    }
                )

    languages = parsed.get("languages")
    if isinstance(languages, list):
        for index, language in enumerate(languages):
            if isinstance(language, str) and language.strip():
                facts.append(
                    {
                        "kind": "language",
                        "fact_key": f"language.{_slug(language)}",
                        "value": language.strip(),
                        "confidence": overall,
                    }
                )
            elif isinstance(language, dict) and language:
                facts.append(
                    {
                        "kind": "language",
                        "fact_key": f"languages.{index}",
                        "value": language,
                        "confidence": overall,
                    }
                )

    return _dedupe(facts)


def facts_from_profile(
    profile: UserProfile, fields: set[str] | None = None
) -> list[dict[str, Any]]:
    """Map profile fields the user maintains to fact inputs. Pure: no DB access."""

    def wanted(field: str) -> bool:
        return fields is None or field in fields

    facts: list[dict[str, Any]] = []
    if wanted("headline") and profile.headline:
        facts.append({"kind": "headline", "fact_key": "headline", "value": profile.headline})
    if wanted("summary") and profile.summary:
        facts.append({"kind": "summary", "fact_key": "summary", "value": profile.summary})
    if wanted("location") and profile.location:
        facts.append({"kind": "contact", "fact_key": "contact.location", "value": profile.location})
    if wanted("country") and profile.country:
        facts.append({"kind": "contact", "fact_key": "contact.country", "value": profile.country})
    if wanted("timezone") and profile.timezone:
        facts.append({"kind": "contact", "fact_key": "contact.timezone", "value": profile.timezone})
    if wanted("skills") and profile.skills:
        for skill in profile.skills:
            if isinstance(skill, str) and skill.strip():
                facts.append(
                    {
                        "kind": "skill",
                        "fact_key": f"skill.{_slug(skill)}",
                        "value": skill.strip(),
                    }
                )
    if wanted("links") and profile.links:
        for label, url in dict(profile.links).items():
            if isinstance(url, str) and url.strip():
                facts.append(
                    {
                        "kind": "link",
                        "fact_key": f"links.{_slug(str(label))}",
                        "value": url.strip(),
                    }
                )
    for field in ("desired_titles", "desired_locations", "employment_types", "excluded_companies"):
        value = getattr(profile, field, None)
        if wanted(field) and value:
            facts.append(
                {
                    "kind": "preference",
                    "fact_key": f"preference.{field}",
                    "value": list(value),
                }
            )
    if wanted("remote_pref"):
        remote = profile.remote_pref
        remote_value = remote.value if hasattr(remote, "value") else str(remote)
        if remote_value and remote_value != "unknown":
            facts.append(
                {
                    "kind": "preference",
                    "fact_key": "preference.remote_pref",
                    "value": remote_value,
                }
            )
    if wanted("years_experience") and profile.years_experience is not None:
        facts.append(
            {
                "kind": "preference",
                "fact_key": "preference.years_experience",
                "value": profile.years_experience,
            }
        )
    if (wanted("min_salary") or wanted("salary_currency")) and profile.min_salary is not None:
        facts.append(
            {
                "kind": "preference",
                "fact_key": "preference.min_salary",
                "value": {
                    "amount": profile.min_salary,
                    "currency": profile.salary_currency,
                },
            }
        )
    return _dedupe(facts)


async def _active_fact(db: AsyncSession, user_id: str, fact_key: str) -> UserFact | None:
    return await db.scalar(
        select(UserFact).where(
            UserFact.user_id == user_id,
            UserFact.fact_key == fact_key,
            UserFact.superseded_by.is_(None),
        )
    )


async def _owned_fact(
    db: AsyncSession, user: User, fact_id: str, *, active_only: bool = True
) -> UserFact:
    fact = await db.get(UserFact, fact_id)
    if fact is None or str(fact.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Fact not found.")
    if active_only and fact.superseded_by is not None:
        raise ApiError(404, "NOT_FOUND", "Fact not found.")
    return fact


async def upsert_fact(
    db: AsyncSession,
    user_id: str,
    *,
    kind: str,
    fact_key: str,
    value: Any,
    source: MemorySource,
    confidence: float | None = None,
    confirm: bool = False,
) -> tuple[UserFact, str]:
    """Create or supersede the active fact for ``fact_key``. Flushes, never commits.

    Returns (fact, action) where action is created|updated|unchanged|conflict.
    A confirmed user-edit fact is never overwritten by resume-derived sync:
    the conflict is recorded as a memory event and the existing fact wins.
    """
    _validate_kind(kind)
    existing = await _active_fact(db, user_id, fact_key)
    if existing is not None and existing.value == value:
        if confidence is not None and existing.confidence != confidence:
            existing.confidence = confidence
        if confirm and existing.confirmed_at is None:
            existing.confirmed_at = _now()
        return existing, "unchanged"

    if (
        existing is not None
        and source == MemorySource.resume
        and _source_value(existing.source) == MemorySource.user_edit.value
        and existing.confirmed_at is not None
    ):
        _record_event(
            db,
            user_id,
            "fact.conflict_skipped",
            "fact",
            str(existing.id),
            {"fact_key": fact_key, "reason": "confirmed_user_edit_wins"},
        )
        await db.flush()
        return existing, "conflict"

    now = _now()
    fact = UserFact(
        id=str(uuid4()),
        user_id=user_id,
        kind=kind,
        fact_key=fact_key,
        value=value,
        source=source,
        confidence=confidence,
        confirmed_at=now if confirm else None,
        version=int(existing.version or 1) + 1 if existing else 1,
    )
    if existing is not None:
        # Supersede first (FK is deferred), then insert: the partial unique
        # index would reject two simultaneously active rows for one key.
        existing.superseded_by = str(fact.id)
        await db.flush()
    db.add(fact)
    await db.flush()
    if existing is not None:
        _record_event(
            db,
            user_id,
            "fact.superseded",
            "fact",
            str(existing.id),
            {"fact_key": fact_key, "superseded_by": str(fact.id)},
        )
    _record_event(
        db,
        user_id,
        "fact.created",
        "fact",
        str(fact.id),
        {
            "fact_key": fact_key,
            "kind": kind,
            "source": source.value,
            "version": fact.version,
            "supersedes": str(existing.id) if existing else None,
        },
    )
    await db.flush()
    return fact, "updated" if existing else "created"


async def sync_facts(
    db: AsyncSession,
    user_id: str,
    facts: list[dict[str, Any]],
    *,
    source: MemorySource,
    confirm: bool = False,
) -> dict[str, int]:
    counts = {"synced": 0, "created": 0, "updated": 0, "unchanged": 0, "conflicts": 0}
    for fact in facts:
        _, action = await upsert_fact(
            db,
            user_id,
            kind=str(fact["kind"]),
            fact_key=str(fact["fact_key"]),
            value=fact["value"],
            source=source,
            confidence=_clamp_confidence(fact.get("confidence")),
            confirm=confirm,
        )
        counts["synced"] += 1
        if action == "created":
            counts["created"] += 1
        elif action == "updated":
            counts["updated"] += 1
        elif action == "conflict":
            counts["conflicts"] += 1
        else:
            counts["unchanged"] += 1
    return counts


async def sync_from_parsed_resume(
    db: AsyncSession,
    user_id: str,
    parsed: dict[str, Any],
    *,
    source: MemorySource = MemorySource.resume,
    confirm: bool = False,
) -> dict[str, int]:
    return await sync_facts(
        db, user_id, facts_from_parsed_resume(parsed), source=source, confirm=confirm
    )


async def sync_from_profile(
    db: AsyncSession,
    user_id: str,
    profile: UserProfile,
    *,
    fields: set[str] | None = None,
) -> dict[str, int]:
    """Explicit profile edits are user-confirmed facts (source=user_edit)."""
    return await sync_facts(
        db,
        user_id,
        facts_from_profile(profile, fields),
        source=MemorySource.user_edit,
        confirm=True,
    )


async def sync_facts_from_resume(
    db: AsyncSession, user: User, resume_id: str | None = None
) -> SyncOut:
    stmt = select(Resume).where(
        Resume.user_id == user.id,
        Resume.kind == ResumeKind.master,
        Resume.parse_status == ParseStatus.parsed,
        Resume.parsed_json.is_not(None),
    )
    if resume_id:
        stmt = stmt.where(Resume.id == resume_id)
    resume = await db.scalar(stmt.order_by(Resume.created_at.desc()))
    if resume is None:
        raise ApiError(404, "NOT_FOUND", "No parsed master resume found.")
    parsed = resume.parsed_json if isinstance(resume.parsed_json, dict) else {}
    counts = await sync_from_parsed_resume(db, str(user.id), parsed)
    await db.commit()
    return SyncOut(resume_id=str(resume.id), **counts)


async def list_facts(
    db: AsyncSession,
    user: User,
    *,
    kind: str | None = None,
    confirmed_only: bool = False,
    include_superseded: bool = False,
    limit: int = 200,
) -> list[FactOut]:
    if kind is not None:
        _validate_kind(kind)
    stmt = select(UserFact).where(UserFact.user_id == user.id)
    if kind:
        stmt = stmt.where(UserFact.kind == kind)
    if confirmed_only:
        stmt = stmt.where(UserFact.confirmed_at.is_not(None))
    if not include_superseded:
        stmt = stmt.where(UserFact.superseded_by.is_(None))
    rows = await db.scalars(
        stmt.order_by(UserFact.kind.asc(), UserFact.fact_key.asc()).limit(limit)
    )
    return [_fact_out(fact) for fact in rows.all()]


async def get_confirmed_facts(db: AsyncSession, user_id: str) -> list[UserFact]:
    """Only confirmed, active facts may enter generation / form filling."""
    rows = await db.scalars(
        select(UserFact).where(
            UserFact.user_id == user_id,
            UserFact.superseded_by.is_(None),
            UserFact.confirmed_at.is_not(None),
        )
    )
    return list(rows.all())


async def touch_facts_used(db: AsyncSession, user_id: str, fact_ids: list[str]) -> None:
    for fact in await get_confirmed_facts(db, user_id):
        if str(fact.id) in fact_ids:
            fact.last_used_at = _now()
    await db.flush()


async def create_fact(
    db: AsyncSession,
    user: User,
    *,
    kind: str,
    fact_key: str,
    value: Any,
    source: str,
    confidence: float | None,
) -> FactOut:
    fact, _ = await upsert_fact(
        db,
        str(user.id),
        kind=kind,
        fact_key=fact_key,
        value=value,
        source=_parse_source(source),
        confidence=confidence,
        confirm=False,
    )
    await db.commit()
    await db.refresh(fact)
    return _fact_out(fact)


async def update_fact(
    db: AsyncSession, user: User, fact_id: str, updates: dict[str, Any]
) -> FactOut:
    fact = await _owned_fact(db, user, fact_id)
    if updates:
        if "value" in updates:
            fact.value = updates["value"]
        if "source" in updates and updates["source"] is not None:
            fact.source = _parse_source(str(updates["source"]))
        if "confidence" in updates:
            fact.confidence = updates["confidence"]
        fact.version = int(fact.version or 1) + 1
        fact.confirmed_at = None
        _record_event(
            db,
            str(user.id),
            "fact.updated",
            "fact",
            str(fact.id),
            {"fact_key": fact.fact_key, "version": fact.version, "fields": sorted(updates)},
        )
        await db.commit()
        await db.refresh(fact)
    return _fact_out(fact)


async def confirm_fact(db: AsyncSession, user: User, fact_id: str) -> FactOut:
    fact = await _owned_fact(db, user, fact_id)
    if fact.confirmed_at is None:
        fact.confirmed_at = _now()
        _record_event(
            db,
            str(user.id),
            "fact.confirmed",
            "fact",
            str(fact.id),
            {"fact_key": fact.fact_key},
        )
        await db.commit()
        await db.refresh(fact)
    return _fact_out(fact)


async def forget_fact(db: AsyncSession, user: User, fact_id: str) -> None:
    fact = await _owned_fact(db, user, fact_id, active_only=False)
    _record_event(
        db,
        str(user.id),
        "fact.forgotten",
        "fact",
        str(fact.id),
        {"fact_key": fact.fact_key, "kind": fact.kind},
    )
    await db.flush()
    # Delete the whole version chain for this key: deleting only the active
    # row would let ON DELETE SET NULL resurrect superseded versions.
    await db.execute(
        delete(UserFact).where(UserFact.user_id == user.id, UserFact.fact_key == fact.fact_key)
    )
    await db.commit()


async def forget_entity(db: AsyncSession, user: User, entity: str, entity_id: str) -> None:
    if entity == "fact":
        await forget_fact(db, user, entity_id)
    elif entity == "answer":
        await forget_answer(db, user, entity_id)
    else:
        raise ApiError(422, "VALIDATION_ERROR", f"Unsupported entity: {entity}")


async def get_provenance(
    db: AsyncSession, user: User, entity: str, entity_id: str
) -> ProvenanceOut:
    if entity == "fact":
        fact = await _owned_fact(db, user, entity_id, active_only=False)
        rows = await db.scalars(
            select(MemoryEvent)
            .where(MemoryEvent.user_id == user.id, MemoryEvent.entity == "fact")
            .order_by(MemoryEvent.created_at.asc(), MemoryEvent.id.asc())
        )
        history = [
            _event_out(event)
            for event in rows.all()
            if event.entity_id == str(fact.id)
            or dict(event.payload or {}).get("supersedes") == str(fact.id)
            or dict(event.payload or {}).get("superseded_by") == str(fact.id)
        ]
        return ProvenanceOut(fact=_fact_out(fact), history=history)
    if entity == "answer":
        answer = await _owned_answer(db, user, entity_id)
        rows = await db.scalars(
            select(MemoryEvent)
            .where(MemoryEvent.user_id == user.id, MemoryEvent.entity == "answer")
            .order_by(MemoryEvent.created_at.asc(), MemoryEvent.id.asc())
        )
        history = [
            _event_out(event) for event in rows.all() if event.entity_id == str(answer.id)
        ]
        return ProvenanceOut(answer=_answer_out(answer), history=history)
    raise ApiError(422, "VALIDATION_ERROR", f"Unsupported entity: {entity}")


# ---------------------------------------------------------------------------
# Answer bank (F-MEM-02)
# ---------------------------------------------------------------------------

ANSWER_TYPES = {"text", "choice", "boolean", "number", "file"}
REUSE_SIMILARITY_THRESHOLD = 0.6
VECTOR_REUSE_THRESHOLD = 0.75


async def _embed_question(text: str) -> list[float] | None:
    """Best-effort question embedding; None keeps token-similarity paths."""
    from app.integrations.vector.embeddings import embed_or_none

    return await embed_or_none(text)


def _vector_candidate_scores(
    rows: list[ApplicationAnswer], similarities: dict[str, float]
) -> list[tuple[float, ApplicationAnswer]]:
    return [
        (similarities[str(row.id)], row)
        for row in rows
        if str(row.id) in similarities
    ]


def normalize_question(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def question_key_for(text: str) -> str:
    return hashlib.sha256(normalize_question(text).encode()).hexdigest()


def question_similarity(first: str, second: str) -> float:
    """Token-set Jaccard similarity of two questions (0.0-1.0). Pure."""
    first_tokens = set(normalize_question(first).split())
    second_tokens = set(normalize_question(second).split())
    if not first_tokens or not second_tokens:
        return 0.0
    if first_tokens == second_tokens:
        return 1.0
    union = first_tokens | second_tokens
    return len(first_tokens & second_tokens) / len(union)


def _validate_answer_type(answer_type: str) -> str:
    if answer_type not in ANSWER_TYPES:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid answer_type: {answer_type}")
    return answer_type


def _answer_out(answer: ApplicationAnswer, score: float | None = None) -> AnswerOut:
    return AnswerOut(
        id=str(answer.id),
        question_text=answer.question_text,
        question_key=answer.question_key,
        answer=answer.answer,
        answer_type=answer.answer_type,
        source=_source_value(answer.source),
        consent_to_reuse=bool(answer.consent_to_reuse),
        confirmed_at=answer.confirmed_at.isoformat() if answer.confirmed_at else None,
        version=int(answer.version or 1),
        last_used_at=answer.last_used_at.isoformat() if answer.last_used_at else None,
        use_count=int(answer.use_count or 0),
        score=score,
        created_at=answer.created_at.isoformat() if answer.created_at else None,
        updated_at=answer.updated_at.isoformat() if answer.updated_at else None,
    )


async def _owned_answer(db: AsyncSession, user: User, answer_id: str) -> ApplicationAnswer:
    answer = await db.get(ApplicationAnswer, answer_id)
    if answer is None or str(answer.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Answer not found.")
    return answer


async def create_answer(
    db: AsyncSession,
    user: User,
    *,
    question_text: str,
    answer: Any,
    answer_type: str,
    consent_to_reuse: bool,
    source: str,
) -> AnswerOut:
    _validate_answer_type(answer_type)
    parsed_source = _parse_source(source)
    question_key = question_key_for(question_text)
    existing = await db.scalar(
        select(ApplicationAnswer).where(
            ApplicationAnswer.user_id == user.id,
            ApplicationAnswer.question_key == question_key,
        )
    )
    embedding = await _embed_question(question_text)
    if existing is not None:
        existing.question_text = question_text
        existing.embedding = embedding
        existing.answer = answer
        existing.answer_type = answer_type
        existing.source = parsed_source
        existing.consent_to_reuse = consent_to_reuse
        existing.version = int(existing.version or 1) + 1
        existing.confirmed_at = None
        _record_event(
            db,
            str(user.id),
            "answer.updated",
            "answer",
            str(existing.id),
            {"question_key": question_key, "version": existing.version},
        )
        await db.commit()
        await db.refresh(existing)
        return _answer_out(existing)

    created = ApplicationAnswer(
        id=str(uuid4()),
        user_id=str(user.id),
        question_key=question_key,
        question_text=question_text,
        answer=answer,
        answer_type=answer_type,
        source=parsed_source,
        consent_to_reuse=consent_to_reuse,
        embedding=embedding,
    )
    db.add(created)
    await db.flush()
    _record_event(
        db,
        str(user.id),
        "answer.created",
        "answer",
        str(created.id),
        {"question_key": question_key, "answer_type": answer_type},
    )
    await db.commit()
    await db.refresh(created)
    return _answer_out(created)


async def list_answers(
    db: AsyncSession,
    user: User,
    *,
    query: str | None = None,
    confirmed_only: bool = False,
    consent_only: bool = False,
    limit: int = 200,
) -> list[AnswerOut]:
    stmt = select(ApplicationAnswer).where(ApplicationAnswer.user_id == user.id)
    if confirmed_only:
        stmt = stmt.where(ApplicationAnswer.confirmed_at.is_not(None))
    if consent_only:
        stmt = stmt.where(ApplicationAnswer.consent_to_reuse.is_(True))
    rows = list(
        (
            await db.scalars(
                stmt.order_by(ApplicationAnswer.updated_at.desc()).limit(500)
            )
        ).all()
    )
    if query:
        scored = [
            (_answer_out(row, score=question_similarity(query, row.question_text)), row)
            for row in rows
        ]
        ranked = sorted(
            (pair for pair in scored if pair[0].score and pair[0].score > 0),
            key=lambda pair: (-(pair[0].score or 0.0), pair[1].updated_at or _now()),
        )
        return [out for out, _ in ranked[:limit]]
    return [_answer_out(row) for row in rows[:limit]]


async def confirm_answer(db: AsyncSession, user: User, answer_id: str) -> AnswerOut:
    answer = await _owned_answer(db, user, answer_id)
    if answer.confirmed_at is None:
        answer.confirmed_at = _now()
        _record_event(
            db,
            str(user.id),
            "answer.confirmed",
            "answer",
            str(answer.id),
            {"question_key": answer.question_key},
        )
        await db.commit()
        await db.refresh(answer)
    return _answer_out(answer)


async def update_answer(
    db: AsyncSession, user: User, answer_id: str, updates: dict[str, Any]
) -> AnswerOut:
    answer = await _owned_answer(db, user, answer_id)
    if updates:
        if "answer" in updates:
            answer.answer = updates["answer"]
        if "answer_type" in updates and updates["answer_type"] is not None:
            answer.answer_type = _validate_answer_type(str(updates["answer_type"]))
        if "consent_to_reuse" in updates and updates["consent_to_reuse"] is not None:
            answer.consent_to_reuse = bool(updates["consent_to_reuse"])
        if "source" in updates and updates["source"] is not None:
            answer.source = _parse_source(str(updates["source"]))
        answer.version = int(answer.version or 1) + 1
        answer.confirmed_at = None
        _record_event(
            db,
            str(user.id),
            "answer.updated",
            "answer",
            str(answer.id),
            {"question_key": answer.question_key, "version": answer.version},
        )
        await db.commit()
        await db.refresh(answer)
    return _answer_out(answer)


async def forget_answer(db: AsyncSession, user: User, answer_id: str) -> None:
    answer = await _owned_answer(db, user, answer_id)
    _record_event(
        db,
        str(user.id),
        "answer.forgotten",
        "answer",
        str(answer.id),
        {"question_key": answer.question_key},
    )
    await db.flush()
    await db.delete(answer)
    await db.commit()


async def get_reusable_answer(
    db: AsyncSession, user_id: str, question_text: str
) -> ApplicationAnswer | None:
    """Only confirmed, consented answers are reusable. Flushes, never commits.

    Precedence: exact canonical key → vector similarity (embeddings enabled
    and a stored vector within VECTOR_REUSE_THRESHOLD) → token similarity
    (REUSE_SIMILARITY_THRESHOLD). Vector search is user-scoped in SQL.
    """
    rows = list(
        (
            await db.scalars(
                select(ApplicationAnswer).where(
                    ApplicationAnswer.user_id == user_id,
                    ApplicationAnswer.confirmed_at.is_not(None),
                    ApplicationAnswer.consent_to_reuse.is_(True),
                )
            )
        ).all()
    )
    key = question_key_for(question_text)
    exact = next((row for row in rows if row.question_key == key), None)
    by_id = {str(row.id): row for row in rows}
    best = exact
    if best is None:
        embedding = await _embed_question(question_text)
        if embedding is not None:
            try:
                from app.integrations.vector import get_vector_store

                hits = await get_vector_store(db).similar_answers(
                    user_id=user_id, embedding=embedding, limit=20
                )
            except Exception:
                hits = []
            similarities = {
                str(hit["answer_id"]): float(hit["similarity"])
                for hit in hits
                if str(hit["answer_id"]) in by_id
            }
            scored = [
                pair
                for pair in _vector_candidate_scores(rows, similarities)
                if pair[0] >= VECTOR_REUSE_THRESHOLD
            ]
            if scored:
                best = max(scored, key=lambda pair: pair[0])[1]
    if best is None:
        scored = [
            (question_similarity(question_text, row.question_text), row) for row in rows
        ]
        scored = [pair for pair in scored if pair[0] >= REUSE_SIMILARITY_THRESHOLD]
        if scored:
            best = max(scored, key=lambda pair: pair[0])[1]
    if best is not None:
        best.use_count = int(best.use_count or 0) + 1
        best.last_used_at = _now()
        await db.flush()
    return best


async def export_memory(db: AsyncSession, user: User) -> dict[str, Any]:
    from app.modules.memory.preferences import get_preferences

    facts = await list_facts(db, user, include_superseded=True, limit=1000)
    answers = await list_answers(db, user, limit=1000)
    preferences = await get_preferences(db, user, signals_limit=1000)
    rows = await db.scalars(
        select(MemoryEvent)
        .where(MemoryEvent.user_id == user.id)
        .order_by(MemoryEvent.created_at.asc(), MemoryEvent.id.asc())
        .limit(1000)
    )
    return {
        "exported_at": _now().isoformat(),
        "facts": [fact.model_dump() for fact in facts],
        "answers": [answer.model_dump() for answer in answers],
        "preferences": preferences,
        "events": [_event_out(event).model_dump() for event in rows.all()],
    }
