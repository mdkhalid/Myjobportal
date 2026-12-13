import asyncio
import sys
import uuid

from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import User, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.memory.service import (
    confirm_answer,
    create_answer,
    get_reusable_answer,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"answers-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Answers Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"answers-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.commit()

        question = "Are you authorized to work in the EU?"
        created = await create_answer(
            db,
            user,
            question_text=question,
            answer=True,
            answer_type="boolean",
            consent_to_reuse=True,
            source="application_answer",
        )

        # Unconfirmed answers are never reused, even with consent.
        _check(
            await get_reusable_answer(db, str(user.id), question) is None,
            "unconfirmed answer must not be reusable",
        )

        await confirm_answer(db, user, created.id)
        hit = await get_reusable_answer(db, str(user.id), "are you authorized to work in the eu")
        _check(hit is not None, "confirmed+consented answer must be reusable")
        _check(hit.use_count == 1, f"use_count must increment, got {hit.use_count}")
        _check(hit.last_used_at is not None, "last_used_at must be set on reuse")
        await db.commit()

        # Similar (not identical) questions reuse above the similarity threshold.
        similar = await get_reusable_answer(
            db, str(user.id), "Are you authorized to work in India?"
        )
        _check(similar is not None and similar.id == hit.id, "similar question must reuse")
        _check(similar.use_count == 2, "use_count must increment on similar reuse")
        await db.commit()

        _check(
            await get_reusable_answer(db, str(user.id), "What is your favourite colour?")
            is None,
            "unrelated question must not reuse",
        )

        # Without consent, even confirmed answers are never reused.
        no_consent = await create_answer(
            db,
            user,
            question_text="What is your notice period?",
            answer="30 days",
            answer_type="text",
            consent_to_reuse=False,
            source="application_answer",
        )
        await confirm_answer(db, user, no_consent.id)
        _check(
            await get_reusable_answer(db, str(user.id), "What is your notice period?")
            is None,
            "unconsented answer must not be reusable",
        )

        # Cross-user reuse/confirm isolation.
        _check(
            await get_reusable_answer(db, str(other.id), question) is None,
            "other user must not reuse the answer",
        )
        try:
            await confirm_answer(db, other, created.id)
        except ApiError as exc:
            _check(exc.status_code == 404, f"expected 404 cross-user, got {exc.status_code}")
        else:
            _check(False, "cross-user confirm must fail")

    print("answers check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
