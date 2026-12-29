"""Skill roadmap (Phase 5): aggregate missing skills → prioritized plan.

Built on the existing skill-gap aggregation (``get_skill_gaps``): gaps are
prioritized by frequency across the user's top matches, each step explains
itself from the data (never invented), and gets deterministic learning
actions. An optional LLM pass may enrich action text only — it can never
add/remove/reorder skills — and falls back silently.
"""

from __future__ import annotations

import logging
from typing import Any

from app.db.models import User
from app.modules.career.schemas import RoadmapStepOut, SkillRoadmapOut
from app.modules.matching.service import get_skill_gaps

logger = logging.getLogger(__name__)

ROADMAP_MODEL_VERSION = "skill-roadmap-v1-deterministic"


def _why(skill: str, count: int, matches_considered: int) -> str:
    if matches_considered <= 0:
        return f"'{skill}' appears in your missing-skill signals."
    share = count / matches_considered
    return (
        f"'{skill}' is missing from {count} of your top {matches_considered} "
        f"matches ({share:.0%}) — learning it directly widens your qualified pool."
    )


def _actions_for(skill: str) -> list[str]:
    return [
        f"Build a small portfolio project demonstrating {skill} end-to-end.",
        f"Add {skill} to your profile only after completing the project above.",
        f"Re-run matching after adding {skill} to see newly unlocked roles.",
    ]


def build_roadmap(
    gaps: list[tuple[str, int]],
    *,
    matches_considered: int,
) -> SkillRoadmapOut:
    """Pure: turn ranked (skill, count) gaps into a prioritized roadmap."""
    total = sum(count for _, count in gaps)
    items: list[RoadmapStepOut] = []
    for index, (skill, count) in enumerate(gaps):
        items.append(
            RoadmapStepOut(
                skill=skill,
                priority=index + 1,
                share=round(count / total, 4) if total else 0.0,
                why=_why(skill, count, matches_considered),
                actions=_actions_for(skill),
            )
        )
    return SkillRoadmapOut(
        items=items,
        matches_considered=matches_considered,
        total_gap_mentions=total,
        generated_by=ROADMAP_MODEL_VERSION,
    )


async def _enrich_with_llm(roadmap: SkillRoadmapOut) -> SkillRoadmapOut:
    """Optional: rewrite action text via LLM. Skills/order/counts immutable."""
    try:
        from app.core.config import get_settings
        from app.integrations.llm import (
            chat_model_for,
            chat_provider,
            llm_enabled,
        )

        settings = get_settings()
        if not llm_enabled() or not settings.feature_llm_agent:
            return roadmap
        lines = "\n".join(
            f"{item.priority}. {item.skill} ({item.share:.0%} of gaps)"
            for item in roadmap.items[:10]
        )
        provider = chat_provider()
        result = await provider.chat_json(
            system=(
                "You write short, concrete learning actions. Respond with a "
                "single JSON object only: {\"actions\": {\"<skill>\": "
                "[\"action\", \"action\", \"action\"]}}. Use exactly the "
                "provided skill names as keys; never add new skills."
            ),
            user=f"Prioritized missing skills:\n{lines}",
            model=chat_model_for(provider.name),
            temperature=0.0,
        )
        payload = result.json()
        actions_by_skill = payload.get("actions") if isinstance(payload, dict) else None
        if not isinstance(actions_by_skill, dict):
            return roadmap
        enriched: list[RoadmapStepOut] = []
        for item in roadmap.items:
            raw = actions_by_skill.get(item.skill)
            actions = (
                [str(a).strip()[:300] for a in raw if isinstance(a, str) and a.strip()][:3]
                if isinstance(raw, list)
                else []
            )
            enriched.append(
                item.model_copy(update={"actions": actions or item.actions})
            )
        return roadmap.model_copy(
            update={
                "items": enriched,
                "generated_by": f"{ROADMAP_MODEL_VERSION}+{result.provider}:{result.model}",
            }
        )
    except Exception as exc:  # enrichment is best-effort by design
        logger.info("Skill roadmap LLM enrichment skipped: %s", exc)
        return roadmap


async def get_skill_roadmap(
    db: Any,
    user: User,
    *,
    min_score: float | None = None,
    limit: int = 10,
    match_limit: int = 100,
) -> SkillRoadmapOut:
    gaps = await get_skill_gaps(
        db, user, min_score=min_score, limit=limit, match_limit=match_limit
    )
    pairs = [(item.skill, item.count) for item in gaps.items]
    roadmap = build_roadmap(pairs, matches_considered=gaps.matches_considered)
    return await _enrich_with_llm(roadmap)


__all__ = [
    "ROADMAP_MODEL_VERSION",
    "build_roadmap",
    "get_skill_roadmap",
]
