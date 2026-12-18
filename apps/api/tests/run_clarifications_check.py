from __future__ import annotations

import asyncio
import sys
import uuid
from typing import Any

from sqlalchemy import select

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    AgentClarification,
    Match,
    ParseStatus,
    RemoteType,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.modules.agent.clarifications import answer_clarification, list_clarifications
from app.modules.agent.service import run_matching_agent
from app.modules.ingestion.service import ingest_source
from app.modules.memory.service import list_facts, sync_from_parsed_resume, sync_from_profile
from app.modules.resumes.parser import parse_resume_text
from tests.test_jobs import FakeAdapter


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def _make_user(
    db: Any,
    suffix: str,
    label: str,
    *,
    parsed_override: dict[str, Any] | None = None,
    profile_fields: dict[str, Any] | None = None,
) -> tuple[User, Resume]:
    email = f"clar-{label}-{suffix}@example.com"
    user = User(
        email=email,
        password_hash=hash_password("correct-horse-battery"),
        full_name=f"Clarification {label}",
        role=UserRole.user,
        status=UserStatus.active,
    )
    db.add(user)
    await db.flush()

    text = (
        "Clarification Tester\n"
        f"{email}\n"
        "+91 9876543210\n"
        "Senior Backend Engineer with Python FastAPI PostgreSQL Redis Docker experience.\n"
        "Built APIs with FastAPI and PostgreSQL. Used Redis for caching.\n"
    )
    parsed = parse_resume_text(text)
    if parsed_override:
        for key, value in parsed_override.items():
            if isinstance(value, dict) and isinstance(parsed.get(key), dict):
                parsed[key] = {**parsed[key], **value}
            else:
                parsed[key] = value
    resume = Resume(
        user_id=user.id,
        kind=ResumeKind.master,
        title="cv.pdf",
        file_key=f"users/{user.id}/resumes/test/cv.pdf",
        file_mime="application/pdf",
        file_size=100,
        content_hash=uuid.uuid4().hex,
        parse_status=ParseStatus.parsed,
        parsed_json=parsed,
        version=1,
    )
    db.add(resume)
    await db.flush()

    fields = profile_fields or {}
    profile = UserProfile(
        user_id=user.id,
        skills=parsed.get("skills") or [],
        **fields,
    )
    db.add(profile)
    await db.flush()
    await sync_from_parsed_resume(db, str(user.id), parsed)
    if fields:
        await sync_from_profile(db, str(user.id), profile, fields=set(fields))
    await db.commit()
    return user, resume


async def _pending_for(db: Any, user: User) -> list[AgentClarification]:
    rows = await db.scalars(
        select(AgentClarification)
        .where(AgentClarification.user_id == user.id, AgentClarification.status == "pending")
        .order_by(AgentClarification.fact_key.asc())
    )
    return list(rows.all())


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        await ingest_source(db, "fake", adapter=FakeAdapter())

        # 1. Missing required facts halt the agent with bounded clarifications.
        missing_user, _ = await _make_user(db, suffix, "missing")
        detail = await run_matching_agent(db, missing_user)
        _check(detail.status == "awaiting_user", f"expected awaiting_user, got {detail.status}")
        _check(
            [step.tool for step in detail.step_records]
            == ["plan", "get_master_resume", "get_user_facts", "ask_user"],
            f"unexpected halted steps: {[s.tool for s in detail.step_records]}",
        )
        _check(
            detail.output is not None and detail.output.get("halted") == "awaiting_user",
            "halted output",
        )
        pending = await _pending_for(db, missing_user)
        _check(len(pending) == 3, f"expected 3 missing clarifications, got {len(pending)}")
        keys = {row.fact_key for row in pending}
        _check(
            keys == {"preference.remote_pref", "contact.country", "preference.years_experience"},
            f"unexpected missing keys: {keys}",
        )
        matches_after_halt = list(
            (await db.scalars(select(Match).where(Match.user_id == missing_user.id))).all()
        )
        _check(not matches_after_halt, "halted agent must not persist matches")

        # Rerun dedupes pending requests instead of asking again.
        rerun = await run_matching_agent(db, missing_user)
        _check(rerun.status == "awaiting_user", "rerun must stay halted")
        again = await _pending_for(db, missing_user)
        _check(
            {row.id for row in again} == {row.id for row in pending},
            "rerun must reuse pending clarifications",
        )

        by_key = {row.fact_key: row for row in pending}
        # Invalid answers are rejected and the clarification stays pending.
        try:
            await answer_clarification(
                db, missing_user, str(by_key["preference.remote_pref"].id), "moon"
            )
        except ApiError as exc:
            _check(exc.code == "VALIDATION_ERROR", f"unexpected error code {exc.code}")
        else:
            _check(False, "invalid remote preference must be rejected")
        refreshed = await db.get(AgentClarification, by_key["preference.remote_pref"].id)
        _check(
            refreshed is not None and refreshed.status == "pending",
            "invalid answer changed state",
        )

        # Valid answers confirm facts, mirror the profile, and cannot be replayed.
        answered = await answer_clarification(
            db, missing_user, str(by_key["preference.remote_pref"].id), "hybrid"
        )
        await answer_clarification(db, missing_user, str(by_key["contact.country"].id), "in")
        await answer_clarification(
            db, missing_user, str(by_key["preference.years_experience"].id), 5
        )
        _check(answered.status == "answered", "answer must resolve the clarification")
        facts = {fact.fact_key: fact for fact in await list_facts(db, missing_user)}
        for key in ("preference.remote_pref", "contact.country", "preference.years_experience"):
            _check(facts[key].confirmed_at is not None, f"{key} must be confirmed")
        profile = await db.get(UserProfile, missing_user.id)
        _check(profile is not None and profile.country == "IN", "country mirrors profile")
        _check(
            profile is not None and profile.remote_pref == RemoteType.hybrid,
            "remote mirrors profile",
        )
        _check(profile is not None and profile.years_experience == 5.0, "years mirror profile")
        try:
            await answer_clarification(db, missing_user, str(by_key["contact.country"].id), "US")
        except ApiError as exc:
            _check(exc.code == "INVALID_STATE", f"unexpected error code {exc.code}")
        else:
            _check(False, "answered clarification must reject replay")

        # Cross-user answer attempt is a 404.
        intruder, _ = await _make_user(db, suffix, "intruder", profile_fields={"country": "IN"})
        try:
            await answer_clarification(db, intruder, str(by_key["contact.country"].id), "US")
        except ApiError as exc:
            _check(exc.code == "NOT_FOUND", f"unexpected error code {exc.code}")
        else:
            _check(False, "cross-user clarification answer must be 404")

        # Once all required facts are confirmed, the agent completes and saves matches.
        final = await run_matching_agent(db, missing_user)
        _check(
            final.status == "succeeded",
            f"expected succeeded, got {final.status}: {final.error}",
        )
        tools = [step.tool for step in final.step_records]
        _check("ask_user" not in tools and "save_matches" in tools, f"unexpected tools: {tools}")
        _check(
            list((await db.scalars(select(Match).where(Match.user_id == missing_user.id))).all()),
            "completed agent should persist matches",
        )
        _check(
            await list_clarifications(db, missing_user, status="pending") == [],
            "no pending clarifications after resolution",
        )

        # 2. Conflicting resume vs confirmed fact halts until the user chooses.
        conflict_user, _ = await _make_user(
            db,
            suffix,
            "conflict",
            parsed_override={"contact": {"location": "Mumbai"}},
            profile_fields={
                "country": "IN",
                "remote_pref": RemoteType.hybrid,
                "years_experience": 5.0,
                "location": "Bengaluru",
            },
        )
        conflict_run = await run_matching_agent(db, conflict_user)
        _check(conflict_run.status == "awaiting_user", "conflict must halt the agent")
        conflict_pending = await _pending_for(db, conflict_user)
        _check(
            len(conflict_pending) == 1
            and conflict_pending[0].kind == "conflicting_fact"
            and conflict_pending[0].fact_key == "contact.location",
            "unexpected conflict clarifications: "
            f"{[(p.kind, p.fact_key) for p in conflict_pending]}",
        )
        conflict = conflict_pending[0]
        _check(
            conflict.context.get("resume_value") == "Mumbai"
            and conflict.context.get("confirmed_value") == "Bengaluru",
            "conflict context must carry both values",
        )
        # Answering with an unoffered value is rejected.
        try:
            await answer_clarification(db, conflict_user, str(conflict.id), "Delhi")
        except ApiError as exc:
            _check(exc.code == "VALIDATION_ERROR", f"unexpected error code {exc.code}")
        else:
            _check(False, "conflict answer must match an offered option")

        # Choosing the confirmed value resolves the clarification and suppresses re-asking.
        await answer_clarification(db, conflict_user, str(conflict.id), "Bengaluru")
        resolved_run = await run_matching_agent(db, conflict_user)
        _check(
            resolved_run.status == "succeeded",
            f"resolved conflict must let the agent proceed, got {resolved_run.status}",
        )
        conflict_pending_after = await _pending_for(db, conflict_user)
        _check(not conflict_pending_after, "resolved conflict must not be re-asked")
        refreshed_fact = next(
            (f for f in await list_facts(db, conflict_user) if f.fact_key == "contact.location"),
            None,
        )
        _check(
            refreshed_fact is not None and refreshed_fact.value == "Bengaluru",
            "chosen confirmed value stays confirmed",
        )

    print("clarifications check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
