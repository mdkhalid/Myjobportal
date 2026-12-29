"""Career agent (Phase 5): weekly strategy composed from existing signals.

On-demand and stateless by design: each run composes a 7-day plan from the
skill roadmap (top gaps), salary insights, and the user's top matches.
Bounded (<= 7 day actions, <= 5 roadmap steps) and cost-capped (the optional
LLM pass only rephrases action labels; deterministic fallback always).
No persistence and no background scheduling in this slice.
"""

from __future__ import annotations

import logging
from typing import Any

from app.db.models import User
from app.modules.career.salary import get_salary_insights
from app.modules.career.schemas import CareerPlanOut, DayActionOut
from app.modules.career.service import get_skill_roadmap

logger = logging.getLogger(__name__)

CAREER_MODEL_VERSION = "career-plan-v1-deterministic"
MAX_ROADMAP_STEPS = 5
MAX_DAYS = 7


def build_weekly_plan(
    *,
    roadmap_skills: list[str],
    top_match_titles: list[str],
    median_salary: float | None,
    currency: str,
) -> CareerPlanOut:
    """Pure: deterministic 7-day plan from composed signals."""
    days: list[DayActionOut] = []
    actions_pool: list[tuple[str, str]] = []

    if roadmap_skills:
        actions_pool.append(
            (
                "skills",
                f"Deep-dive session: {roadmap_skills[0]} (top roadmap gap).",
            )
        )
    if len(roadmap_skills) > 1:
        actions_pool.append(
            (
                "skills",
                f"Project sprint: build something concrete with {roadmap_skills[1]}.",
            )
        )
    if top_match_titles:
        actions_pool.append(
            (
                "apply",
                f"Shortlist review: re-check fit for {top_match_titles[0]} and tailor if strong.",
            )
        )
    if median_salary is not None:
        actions_pool.append(
            (
                "market",
                f"Market check: median posted salary is {median_salary:,.0f} {currency}; "
                "align expectations in applications this week.",
            )
        )
    if roadmap_skills:
        actions_pool.append(
            (
                "profile",
                f"Profile update: add {roadmap_skills[0]} only after hands-on practice.",
            )
        )
    actions_pool.append(
        ("reflect", "Weekly review: record what you learned from feedback signals.")
    )
    actions_pool.append(
        ("prep", "Interview drill: rehearse one STAR story from confirmed experience.")
    )

    for day in range(1, MAX_DAYS + 1):
        kind, title = actions_pool[(day - 1) % len(actions_pool)]
        days.append(DayActionOut(day=day, kind=kind, title=title))

    focus = roadmap_skills[0] if roadmap_skills else "profile completeness"
    return CareerPlanOut(
        summary=(
            f"This week: close the '{focus}' gap, keep {len(top_match_titles)} top "
            "match(es) warm, and record one learning signal per day."
        ),
        days=days,
        generated_by=CAREER_MODEL_VERSION,
    )


async def _polish_labels(plan: CareerPlanOut) -> CareerPlanOut:
    """Optional: rephrase day titles only; kinds/days immutable."""
    try:
        from app.core.config import get_settings
        from app.integrations.llm import (
            chat_model_for,
            chat_provider,
            llm_enabled,
        )

        settings = get_settings()
        if not llm_enabled() or not settings.feature_llm_agent:
            return plan
        lines = "\n".join(f"{day.day}. {day.title}" for day in plan.days)
        provider = chat_provider()
        result = await provider.chat_json(
            system=(
                "You rephrase daily plan labels concisely. Respond with a "
                "single JSON object only: {\"days\": [{\"day\": 1, \"title\": "
                "\"...\"}]} with exactly one entry per input day. Do not add "
                "new skills, jobs, employers, or numbers."
            ),
            user=f"Plan:\n{lines}",
            model=chat_model_for(provider.name),
            temperature=0.0,
        )
        payload = result.json()
        entries = payload.get("days") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            return plan
        by_day = {
            int(entry["day"]): str(entry["title"]).strip()[:300]
            for entry in entries
            if isinstance(entry, dict)
            and isinstance(entry.get("day"), int)
            and isinstance(entry.get("title"), str)
        }
        polished = [
            day.model_copy(update={"title": by_day.get(day.day) or day.title})
            for day in plan.days
        ]
        return plan.model_copy(
            update={
                "days": polished,
                "generated_by": f"{CAREER_MODEL_VERSION}+{result.provider}:{result.model}",
            }
        )
    except Exception as exc:
        logger.info("Career plan LLM polish skipped: %s", exc)
        return plan


async def get_career_plan(
    db: Any,
    user: User,
    *,
    limit: int = 5,
    currency: str = "USD",
) -> CareerPlanOut:
    """Compose the weekly plan from roadmap + salary + top matches."""
    limit = max(1, min(limit, MAX_ROADMAP_STEPS))
    roadmap = await get_skill_roadmap(db, user, limit=limit)
    insights = await get_salary_insights(db, currency=currency)

    from sqlalchemy import select

    from app.db.models import Job, Match, MatchStatus

    rows = (
        await db.execute(
            select(Job.title)
            .join(Match, Match.job_id == Job.id)
            .where(Match.user_id == user.id, Match.status != MatchStatus.dismissed)
            .order_by(Match.score.desc())
            .limit(3)
        )
    ).all()
    titles = [str(row[0]) for row in rows]

    plan = build_weekly_plan(
        roadmap_skills=[item.skill for item in roadmap.items],
        top_match_titles=titles,
        median_salary=insights.band.median,
        currency=insights.currency,
    )
    return await _polish_labels(plan)
