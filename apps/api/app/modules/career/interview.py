"""Interview prep (Phase 5): role questions grounded in confirmed facts.

Questions are derived deterministically from the job description/skills and
the user's *confirmed* facts only. STAR scaffolds reference fact IDs and
real bullets — the system never invents stories. An optional LLM pass may
rephrase question text only; grounding (fact IDs, skills, companies) is
validated/dropped on mismatch. No persistence: prep is computed on demand.
"""

from __future__ import annotations

import logging
from typing import Any

from app.db.models import Job, User, UserFact
from app.modules.career.schemas import (
    InterviewPrepOut,
    InterviewQuestionOut,
    StarScaffoldOut,
)
from app.modules.matching.scoring import _job_skills, normalize_skill
from app.modules.memory.service import get_confirmed_facts

logger = logging.getLogger(__name__)

PREP_MODEL_VERSION = "interview-prep-v1-deterministic"


def _skill_fact_map(facts: list[UserFact]) -> dict[str, UserFact]:
    mapping: dict[str, UserFact] = {}
    for fact in facts:
        if fact.kind == "skill" and isinstance(fact.value, str):
            mapping[normalize_skill(fact.value)] = fact
    return mapping


def _experience_facts(facts: list[UserFact]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for fact in facts:
        if fact.kind == "experience" and isinstance(fact.value, dict):
            entries.append({"fact_id": str(fact.id), "value": fact.value})
    return entries


def build_questions(
    *,
    job_title: str,
    job_skills: set[str],
    matched_skills: list[str],
    missing_skills: list[str],
    experience: list[dict[str, Any]],
) -> list[InterviewQuestionOut]:
    """Pure: deterministic question set from job × confirmed-fact overlap."""
    questions: list[InterviewQuestionOut] = []

    for skill in sorted(matched_skills)[:5]:
        scaffold = None
        for entry in experience:
            value = entry["value"]
            bullets = value.get("bullets") if isinstance(value, dict) else None
            if isinstance(bullets, list) and any(
                skill.lower() in str(bullet).lower() for bullet in bullets
            ):
                scaffold = StarScaffoldOut(
                    situation="Use this confirmed experience: "
                    f"{value.get('title') or 'role'} at {value.get('company') or 'company'}.",
                    task=(
                        "Describe the specific problem you owned "
                        f"with {skill} in that role."
                    ),
                    action="Walk through your concrete steps using your real bullets.",
                    result="State only outcomes your confirmed facts support.",
                    fact_ids=[entry["fact_id"]],
                )
                break
        questions.append(
            InterviewQuestionOut(
                kind="technical",
                skill=skill,
                question=f"Tell me about your experience with {skill}.",
                why=f"You have confirmed {skill} experience relevant to {job_title}.",
                star=scaffold,
            )
        )

    for skill in sorted(missing_skills)[:3]:
        questions.append(
            InterviewQuestionOut(
                kind="gap",
                skill=skill,
                question=(
                    f"This role lists {skill}, which is not in your confirmed "
                    "facts yet. How would you ramp up in your first 90 days?"
                ),
                why=f"{skill} appears in the posting but not in your confirmed profile.",
            )
        )

    if experience:
        first = experience[0]["value"]
        questions.append(
            InterviewQuestionOut(
                kind="behavioral",
                skill=None,
                question=(
                    "Tell me about the most impactful project from "
                    f"{first.get('title') or 'your recent role'} at "
                    f"{first.get('company') or 'your employer'}."
                ),
                why="Anchored in your confirmed experience so the story stays truthful.",
                star=StarScaffoldOut(
                    situation="Set the scene from your confirmed role and timeframe.",
                    task="Name the problem you personally owned.",
                    action="Describe your steps using your real bullets.",
                    result="Close with outcomes your confirmed facts support.",
                    fact_ids=[experience[0]["fact_id"]],
                ),
            )
        )

    questions.append(
        InterviewQuestionOut(
            kind="closing",
            skill=None,
            question=f"Why does {job_title} excite you, based on your real experience?",
            why="Keeps the motivation answer grounded in your actual background.",
        )
    )
    return questions


async def _polish_with_llm(
    questions: list[InterviewQuestionOut],
) -> list[InterviewQuestionOut]:
    """Optional: rephrase question text only; grounding fields immutable."""
    try:
        from app.core.config import get_settings
        from app.integrations.llm import (
            chat_model_for,
            chat_provider,
            llm_enabled,
        )

        settings = get_settings()
        if not llm_enabled() or not settings.feature_llm_agent:
            return questions
        lines = "\n".join(
            f"{index + 1}. {item.question}" for index, item in enumerate(questions)
        )
        provider = chat_provider()
        result = await provider.chat_json(
            system=(
                "You rephrase interview questions for clarity. Respond with "
                "a single JSON object only: {\"questions\": [\"rephrased\", "
                "...]} with exactly one entry per input question, in order. "
                "Do not add facts, companies, skills, or metrics."
            ),
            user=f"Questions:\n{lines}",
            model=chat_model_for(provider.name),
            temperature=0.0,
        )
        payload = result.json()
        phrased = payload.get("questions") if isinstance(payload, dict) else None
        if not isinstance(phrased, list) or len(phrased) != len(questions):
            return questions
        polished: list[InterviewQuestionOut] = []
        for item, text in zip(questions, phrased, strict=True):
            replacement = text.strip() if isinstance(text, str) else ""
            polished.append(
                item.model_copy(
                    update={"question": replacement[:500] or item.question}
                )
            )
        return polished
    except Exception as exc:
        logger.info("Interview prep LLM polish skipped: %s", exc)
        return questions


async def get_interview_prep(
    db: Any,
    user: User,
    *,
    job_id: str,
) -> InterviewPrepOut:
    from sqlalchemy import select

    job = await db.scalar(select(Job).where(Job.id == job_id))
    if job is None:
        from app.core.errors import ApiError

        raise ApiError(404, "NOT_FOUND", "Job not found.")

    facts = await get_confirmed_facts(db, str(user.id))
    skill_map = _skill_fact_map(facts)
    job_skills = _job_skills(job)
    matched = sorted(set(skill_map) & job_skills)
    missing = sorted(job_skills - set(skill_map))
    experience = _experience_facts(facts)

    questions = build_questions(
        job_title=job.title,
        job_skills=job_skills,
        matched_skills=matched,
        missing_skills=missing,
        experience=experience,
    )
    questions = await _polish_with_llm(questions)
    return InterviewPrepOut(
        job_id=str(job.id),
        job_title=job.title,
        questions=questions,
        generated_by=PREP_MODEL_VERSION,
    )
