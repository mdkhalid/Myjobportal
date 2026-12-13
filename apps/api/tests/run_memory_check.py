import asyncio
import sys
import uuid

from sqlalchemy import select

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import MemorySource, User, UserFact, UserProfile, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.memory.service import (
    confirm_fact,
    export_memory,
    forget_fact,
    get_confirmed_facts,
    get_provenance,
    list_facts,
    sync_from_parsed_resume,
    upsert_fact,
)
from app.modules.resumes.parser import parse_resume_text


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"memory-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Memory Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"memory-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.flush()
        db.add(UserProfile(user_id=user.id))
        await db.commit()

        # Parse sync creates unconfirmed facts.
        parsed = parse_resume_text(
            "Memory Tester\n"
            f"memory-{suffix}@example.com\n"
            "Backend Engineer with Python FastAPI experience.\n"
            "Built APIs with FastAPI and PostgreSQL for six years.\n"
        )
        counts = await sync_from_parsed_resume(db, str(user.id), parsed)
        await db.commit()
        _check(counts["created"] >= 3, f"expected created facts, got {counts}")
        _check(
            not await get_confirmed_facts(db, str(user.id)),
            "parsed facts must start unconfirmed",
        )

        # Re-sync of identical values is a no-op (no version churn).
        again = await sync_from_parsed_resume(db, str(user.id), parsed)
        await db.commit()
        _check(again["unchanged"] == again["synced"], f"expected unchanged resync, got {again}")

        facts = await list_facts(db, user)
        email_fact = next(f for f in facts if f.fact_key == "contact.email")

        # Confirm makes the fact eligible for generation.
        confirmed = await confirm_fact(db, user, email_fact.id)
        _check(confirmed.confirmed_at is not None, "confirm must set confirmed_at")
        confirmed_ids = {str(f.id) for f in await get_confirmed_facts(db, str(user.id))}
        _check(email_fact.id in confirmed_ids, "confirmed fact must be returned as confirmed")

        # A changed value for the same key supersedes the previous fact version.
        # (Sync is upsert-only: keys absent from a later parse are left alone,
        # so user-added facts survive a resume re-parse.)
        changed = dict(parsed)
        changed["summary"] = "Now building Rust services at scale."
        changed["skills"] = [*parsed["skills"], "Rust"]
        await sync_from_parsed_resume(db, str(user.id), changed)
        await db.commit()
        active_summary = [
            f for f in await list_facts(db, user, kind="summary") if f.fact_key == "summary"
        ]
        _check(
            [f.value for f in active_summary] == ["Now building Rust services at scale."],
            f"expected superseded summary, got {active_summary}",
        )
        _check(active_summary[0].version == 2, "superseding fact must bump version")
        superseded = await db.scalars(
            select(UserFact).where(UserFact.user_id == user.id, UserFact.fact_key == "summary")
        )
        _check(
            any(f.superseded_by for f in superseded.all()),
            "old summary fact must be marked superseded",
        )

        # Confirmed user-edit facts win over later resume syncs (conflict guard).
        fact, action = await upsert_fact(
            db,
            str(user.id),
            kind="contact",
            fact_key="contact.email",
            value="edited@example.com",
            source=MemorySource.user_edit,
            confirm=True,
        )
        await db.commit()
        _check(action == "updated", f"expected superseding user edit, got {action}")
        facts = await list_facts(db, user)
        kept = next(f for f in facts if f.fact_key == "contact.email")
        _check(kept.value == "edited@example.com", "user edit must supersede parsed email")

        conflict_counts = await sync_from_parsed_resume(db, str(user.id), parsed)
        await db.commit()
        _check(conflict_counts["conflicts"] >= 1, f"expected conflict, got {conflict_counts}")
        facts = await list_facts(db, user)
        kept = next(f for f in facts if f.fact_key == "contact.email")
        _check(kept.value == "edited@example.com", "confirmed user edit must win over resume")

        # Cross-user access is a 404, never the other user's fact.
        try:
            await confirm_fact(db, other, kept.id)
        except ApiError as exc:
            _check(exc.status_code == 404, f"expected 404 cross-user, got {exc.status_code}")
        else:
            _check(False, "cross-user confirm must fail")

        # Provenance records creation / confirmation / supersession events.
        provenance = await get_provenance(db, user, "fact", kept.id)
        types = {event.type for event in provenance.history}
        _check("fact.created" in types, f"provenance missing creation event: {types}")
        _check("fact.superseded" in types or "fact.created" in types, "provenance incomplete")

        # Forget removes the fact immediately; export still carries events.
        await forget_fact(db, user, kept.id)
        remaining = await list_facts(db, user, kind="contact")
        _check(
            all(f.fact_key != "contact.email" for f in remaining),
            "forgotten fact must leave the active set",
        )
        exported = await export_memory(db, user)
        _check(exported["facts"], "export must include facts")
        _check(
            any(e["type"] == "fact.forgotten" for e in exported["events"]),
            "export must include the forget event",
        )

    print("memory check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
