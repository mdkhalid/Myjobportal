"""Bounded matching agent loop (F-AGT-01/02/03).

Deterministic planner, tool-only data access, evidence validation with
deterministic fallback, full run/step audit trail. Bounds: <= 8 steps,
<= 40 candidate evaluations per run. The LLM planner/rerank path plugs in
behind the same tools when an LLM gateway is wired; until then the loop is
deterministic and needs no external keys.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ApiError
from app.db.models import AgentRun, AgentStep, User, UserProfile
from app.modules.agent.clarifications import (
    detect_clarification_needs,
    ensure_pending_clarifications,
)
from app.modules.agent.evidence import validate_evaluation
from app.modules.agent.schemas import AgentRunDetailOut, AgentRunOut, AgentStepOut
from app.modules.agent.tools import (
    MODEL_VERSION,
    agent_rationale,
    fallback_rationale,
    get_master_resume_tool,
    get_user_facts_tool,
    save_matches_tool,
    score_candidates_tool,
    search_jobs_tool,
)
from app.modules.memory.preferences import get_learned_weights
from app.modules.notifications.service import publish_notification

MAX_STEPS = 8
MAX_CANDIDATES = 40
SEARCH_FETCH_LIMIT = 200

T = TypeVar("T")


def _hash_payload(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _run_out(run: AgentRun, *, detail: bool = False) -> AgentRunOut:
    base = AgentRunOut(
        id=str(run.id),
        kind=run.kind,
        status=run.status,
        input=dict(run.input or {}),
        output=dict(run.output) if isinstance(run.output, dict) else None,
        model=run.model,
        steps=int(run.steps or 0),
        error=run.error,
        created_at=run.created_at.isoformat() if run.created_at else None,
        finished_at=run.finished_at.isoformat() if run.finished_at else None,
    )
    if detail:
        return AgentRunDetailOut(
            **base.model_dump(),
            step_records=[
                AgentStepOut(
                    idx=int(step.idx),
                    tool=step.tool,
                    input_hash=step.input_hash,
                    output_hash=step.output_hash,
                    evidence_ok=step.evidence_ok,
                    latency_ms=step.latency_ms,
                )
                for step in sorted(run.step_records, key=lambda s: s.idx)
            ],
        )
    return base


async def _record_step(
    db: AsyncSession,
    run: AgentRun,
    tool: str,
    *,
    input_payload: Any,
    output_payload: Any,
    evidence_ok: bool | None = None,
    latency_ms: int | None = None,
) -> None:
    idx = int(run.steps or 0)
    if idx >= MAX_STEPS:
        raise ApiError(422, "AGENT_STEP_BUDGET", "Matching agent exceeded its step budget.")
    db.add(
        AgentStep(
            run_id=run.id,
            idx=idx,
            tool=tool,
            input_hash=_hash_payload(input_payload),
            output_hash=_hash_payload(output_payload),
            evidence_ok=evidence_ok,
            latency_ms=latency_ms,
        )
    )
    run.steps = idx + 1
    await db.flush()


async def _timed(step: Callable[[], Awaitable[T]]) -> tuple[T, int]:
    start = time.perf_counter()
    result = await step()
    return result, int((time.perf_counter() - start) * 1000)


async def run_matching_agent(
    db: AsyncSession,
    user: User,
    *,
    resume_id: str | None = None,
    limit: int = MAX_CANDIDATES,
) -> AgentRunDetailOut:
    limit = max(1, min(limit, MAX_CANDIDATES))
    run = AgentRun(
        user_id=str(user.id),
        kind="match",
        status="running",
        input={"resume_id": resume_id, "limit": limit},
        model=MODEL_VERSION,
        steps=0,
    )
    db.add(run)
    await db.flush()

    try:
        profile = await db.get(UserProfile, user.id)
        if profile is None:
            profile = UserProfile(user_id=user.id)
            db.add(profile)
            await db.flush()

        # Plan step needs facts first for the (optional) LLM planner; the
        # confirmed-facts tool call is recorded right after planning below.
        plan_facts, plan_latency = await _timed(lambda: get_user_facts_tool(db, str(user.id)))
        from app.modules.agent.planner import llm_plan_search

        plan, plan_usage = await llm_plan_search(
            profile=profile, facts=plan_facts, limit=limit
        )
        await _record_step(
            db,
            run,
            "plan",
            input_payload={"resume_id": resume_id, "limit": limit},
            output_payload={
                **plan,
                "planner": (
                    {
                        "prompt_version": plan_usage["prompt_version"],
                        "model": plan_usage["model"],
                        "provider": plan_usage["provider"],
                    }
                    if plan_usage
                    else {"mode": "deterministic"}
                ),
                "max_steps": MAX_STEPS,
                "max_candidates": MAX_CANDIDATES,
            },
            evidence_ok=True,
            latency_ms=plan_latency,
        )

        resume, latency = await _timed(lambda: get_master_resume_tool(db, str(user.id), resume_id))
        await _record_step(
            db,
            run,
            "get_master_resume",
            input_payload={"resume_id": resume_id},
            output_payload={"resume_id": str(resume.id), "version": resume.version},
            latency_ms=latency,
        )

        # Reuse the facts fetched for planning (same query, no second hit).
        facts, latency = plan_facts, plan_latency
        await _record_step(
            db,
            run,
            "get_user_facts",
            input_payload={"confirmed_only": True},
            output_payload={
                "count": len(facts),
                "fact_ids": [str(fact.id) for fact in facts],
            },
            latency_ms=latency,
        )

        parsed = resume.parsed_json if isinstance(resume.parsed_json, dict) else None
        needs = detect_clarification_needs(parsed=parsed, facts=facts)
        clarifications = await ensure_pending_clarifications(
            db, user, needs, run_id=str(run.id)
        )
        if clarifications:
            await _record_step(
                db,
                run,
                "ask_user",
                input_payload={"fact_keys": [str(c.fact_key) for c in clarifications]},
                output_payload={
                    "count": len(clarifications),
                    "clarification_ids": [str(c.id) for c in clarifications],
                },
                evidence_ok=True,
            )
            clarification_ids = [str(c.id) for c in clarifications]
            run.status = "awaiting_user"
            run.output = {
                "count": 0,
                "job_ids": [],
                "clarifications": clarification_ids,
                "questions": [str(c.question) for c in clarifications],
                "halted": "awaiting_user",
            }
            await db.commit()
            run = await _owned_run(db, user, str(run.id))
            detail = _run_out(run, detail=True)
            await publish_notification(
                db,
                user_id=str(user.id),
                type="agent.clarification.required",
                title="Matching agent needs your confirmation",
                body=(
                    f"{len(clarifications)} clarification(s) needed before matching can continue."
                ),
                payload={
                    "clarification_ids": clarification_ids,
                    "agent_run_id": str(run.id),
                },
            )
            return detail  # type: ignore[return-value]

        from app.modules.agent.tools import rank_jobs_by_terms

        jobs, latency = await _timed(
            lambda: search_jobs_tool(
                db, profile=profile, limit=int(plan.get("fetch_limit") or SEARCH_FETCH_LIMIT)
            )
        )
        if plan.get("terms"):
            jobs = rank_jobs_by_terms(jobs, list(plan["terms"]))[: int(
                plan.get("fetch_limit") or SEARCH_FETCH_LIMIT
            )]
        allowed_job_ids = {str(job.id) for job in jobs}
        await _record_step(
            db,
            run,
            "search_jobs",
            input_payload={"limit": int(plan.get("fetch_limit") or SEARCH_FETCH_LIMIT)},
            output_payload={"count": len(jobs), "job_ids": sorted(allowed_job_ids)},
            latency_ms=latency,
        )

        learned = await get_learned_weights(db, str(user.id))

        def _score() -> list[dict[str, Any]]:
            return score_candidates_tool(
                profile=profile, parsed=parsed, facts=facts, jobs=jobs, preferences=learned or None
            )[:limit]

        start = time.perf_counter()
        evaluations = _score()
        latency = int((time.perf_counter() - start) * 1000)
        await _record_step(
            db,
            run,
            "score_candidates",
            input_payload={"job_ids": sorted(allowed_job_ids)},
            output_payload={
                "evaluated": len(evaluations),
                "job_ids": [item["job_id"] for item in evaluations],
                "scores": [item["score"] for item in evaluations],
            },
            latency_ms=latency,
        )

        # Optional LLM rerank (bounded, re-validated below; deterministic
        # order preserved on any failure).
        from app.modules.agent.rerank import llm_rerank

        start = time.perf_counter()
        evaluations, rerank_usage = await llm_rerank(evaluations)
        if rerank_usage is not None:
            evaluations = evaluations[:limit]
            await _record_step(
                db,
                run,
                "llm_rerank",
                input_payload={"job_ids": [item["job_id"] for item in evaluations]},
                output_payload={
                    "ranked": rerank_usage["ranked"],
                    "model": rerank_usage["model"],
                    "prompt_version": rerank_usage["prompt_version"],
                },
                latency_ms=int((time.perf_counter() - start) * 1000),
            )
            run.model = f"{run.model}+{rerank_usage['model']}"

        # Evidence verification; invalid evaluations fall back deterministically.
        confirmed_ids = {str(fact.id) for fact in facts}
        jobs_by_id = {str(job.id): job for job in jobs}
        repaired: list[str] = []
        for evaluation in evaluations:
            job = jobs_by_id[str(evaluation["job_id"])]
            violations = validate_evaluation(
                title=job.title,
                description=job.description,
                evaluation=evaluation,
                confirmed_fact_ids=confirmed_ids,
                allowed_job_ids=allowed_job_ids,
            )
            if violations:
                evaluation["evidence_valid"] = False
                evaluation["persisted_rationale"] = fallback_rationale(evaluation)
                repaired.append(str(evaluation["job_id"]))
            else:
                evaluation["evidence_valid"] = True
                evaluation["persisted_rationale"] = agent_rationale(
                    evaluation, agent_run_id=str(run.id)
                )
        await _record_step(
            db,
            run,
            "verify_evidence",
            input_payload={"job_ids": [item["job_id"] for item in evaluations]},
            output_payload={
                "valid": len(evaluations) - len(repaired),
                "repaired": repaired,
                "violations_repaired": len(repaired),
            },
            evidence_ok=not repaired,
        )

        saved, latency = await _timed(
            lambda: save_matches_tool(
                db,
                user,
                resume,
                evaluations,
                allowed_job_ids=allowed_job_ids,
                agent_run_id=str(run.id),
            )
        )
        await _record_step(
            db,
            run,
            "save_matches",
            input_payload={"job_ids": [item["job_id"] for item in evaluations]},
            output_payload={"saved": saved},
            evidence_ok=not repaired,
            latency_ms=latency,
        )

        top_score = float(evaluations[0]["score"]) if evaluations else 0.0
        run.output = {
            "count": saved,
            "top_score": top_score,
            "job_ids": [item["job_id"] for item in evaluations],
            "repaired_evidence": repaired,
        }
        run.status = "succeeded"
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        # Re-load with steps: commit expires the relationship collection.
        run = await _owned_run(db, user, str(run.id))
    except ApiError as exc:
        run.status = "failed"
        run.error = exc.message
        run.finished_at = datetime.now(timezone.utc)
        await db.commit()
        raise

    # Materialize before publishing (publishing commits and expires attrs).
    detail = _run_out(run, detail=True)
    await publish_notification(
        db,
        user_id=str(user.id),
        type="matches.ready",
        title="New matches are ready",
        body=f"Found {run.output['count'] if run.output else 0} matching jobs.",
        payload={
            "count": run.output.get("count", 0) if run.output else 0,
            "agent_run_id": str(run.id),
        },
    )
    return detail  # type: ignore[return-value]


async def _owned_run(db: AsyncSession, user: User, run_id: str) -> AgentRun:
    run = await db.scalar(
        select(AgentRun)
        .where(AgentRun.id == run_id, AgentRun.user_id == user.id)
        .options(selectinload(AgentRun.step_records))
    )
    if run is None:
        raise ApiError(404, "NOT_FOUND", "Agent run not found.")
    return run


async def get_agent_run(db: AsyncSession, user: User, run_id: str) -> AgentRunDetailOut:
    run = await _owned_run(db, user, run_id)
    return _run_out(run, detail=True)  # type: ignore[return-value]


async def list_agent_runs(
    db: AsyncSession, user: User, *, kind: str | None = "match", limit: int = 20
) -> list[AgentRunOut]:
    stmt = select(AgentRun).where(AgentRun.user_id == user.id)
    if kind:
        stmt = stmt.where(AgentRun.kind == kind)
    rows = await db.scalars(stmt.order_by(AgentRun.created_at.desc()).limit(limit))
    return [_run_out(run) for run in rows.all()]
