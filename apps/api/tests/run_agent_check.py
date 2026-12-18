import asyncio
import sys
import uuid

from sqlalchemy import select

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    Match,
    MatchStatus,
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
from app.modules.agent.service import run_matching_agent
from app.modules.agent.tools import save_matches_tool
from app.modules.ingestion.service import ingest_source
from app.modules.matching.service import get_skill_gaps
from app.modules.memory.service import (
    confirm_fact,
    list_facts,
    sync_from_parsed_resume,
    sync_from_profile,
)
from app.modules.resumes.parser import parse_resume_text
from tests.test_jobs import FakeAdapter


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    email = f"agent-{suffix}@example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Agent Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()

        text = (
            "Agent Tester\n"
            f"{email}\n"
            "Senior Backend Engineer with Python FastAPI PostgreSQL Redis Docker experience.\n"
            "Built APIs with FastAPI and PostgreSQL. Used Redis for caching.\n"
        )
        parsed = parse_resume_text(text)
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
        profile = UserProfile(
            user_id=user.id,
            skills=parsed.get("skills") or [],
            country="IN",
            remote_pref=RemoteType.hybrid,
            years_experience=5.0,
        )
        db.add(profile)
        await db.flush()
        await sync_from_profile(
            db,
            str(user.id),
            profile,
            fields={"country", "remote_pref", "years_experience"},
        )
        await db.commit()

        # Confirm the python skill fact so strengths can cite it.
        await sync_from_parsed_resume(db, str(user.id), parsed)
        await db.commit()
        facts = await list_facts(db, user)
        python_fact = next(f for f in facts if f.fact_key == "skill.python")
        await confirm_fact(db, user, python_fact.id)

        await ingest_source(db, "fake", adapter=FakeAdapter())

        detail = await run_matching_agent(db, user)
        _check(detail.status == "succeeded", f"agent run failed: {detail.error}")
        _check(detail.output is not None and detail.output["count"] >= 1, "expected matches")
        tools = [step.tool for step in detail.step_records]
        _check(detail.steps <= 8, f"step budget exceeded: {detail.steps}")
        _check(
            tools
            == [
                "plan",
                "get_master_resume",
                "get_user_facts",
                "search_jobs",
                "score_candidates",
                "verify_evidence",
                "save_matches",
            ],
            f"unexpected tool sequence: {tools}",
        )
        verify_step = next(s for s in detail.step_records if s.tool == "verify_evidence")
        _check(verify_step.input_hash and verify_step.output_hash, "step hashes must be stored")

        matches = list((await db.scalars(select(Match).where(Match.user_id == user.id))).all())
        _check(matches, "agent must persist matches")
        cited = [
            strength
            for match in matches
            for strength in (match.rationale or {}).get("strengths", [])
            if isinstance(strength, dict) and strength.get("resume_fact_id") == python_fact.id
        ]
        _check(cited, "expected a strength citing the confirmed python fact")

        # Persistence rejects job IDs that search_jobs did not return.
        bogus = {
            "job_id": str(uuid.uuid4()),
            "score": 1.0,
            "semantic_score": 1.0,
            "skill_score": 1.0,
            "experience_score": 1.0,
            "location_score": 1.0,
            "seniority_score": 1.0,
            "recency_score": 1.0,
            "llm_score": None,
            "missing_skills": [],
        }
        try:
            await save_matches_tool(
                db, user, resume, [bogus], allowed_job_ids=set(), agent_run_id="bogus"
            )
        except ApiError as exc:
            _check(exc.code == "AGENT_JOB_NOT_RETRIEVED", f"unexpected error code {exc.code}")
        else:
            _check(False, "save_matches must reject unretrieved job IDs")

        # Reruns preserve user status (saved) instead of resetting to new.
        saved_match = matches[0]
        saved_match.status = MatchStatus.saved
        await db.commit()
        await run_matching_agent(db, user)
        refreshed = await db.get(Match, saved_match.id)
        _check(
            refreshed is not None and refreshed.status == MatchStatus.saved,
            "rerun must preserve saved status",
        )

        # Skill gaps aggregate missing skills and exclude dismissed matches.
        gaps = await get_skill_gaps(db, user)
        _check(gaps.matches_considered >= 1, "skill gaps must consider matches")
        _check(all(item.count >= 1 for item in gaps.items), "skill gap counts must be positive")

    print("agent check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
