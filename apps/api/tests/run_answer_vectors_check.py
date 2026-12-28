import asyncio
import sys
import uuid

from app.core.security import hash_password
from app.db.models import User, UserRole, UserStatus
from app.db.session import async_session_factory
from app.modules.memory.service import (
    confirm_answer,
    create_answer,
    get_reusable_answer,
    question_similarity,
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


SEMANTIC_PAIRS = {
    "are you authorized to work in the eu?": "eu",
    "are you legally permitted to work in europe?": "eu",
    "what is your notice period?": "notice",
    "how much notice do you need to give your current employer?": "notice",
}


def fake_vector(text: str) -> list[float]:
    lowered = text.lower()
    marker = next(
        (tag for phrase, tag in SEMANTIC_PAIRS.items() if phrase in lowered), "other"
    )
    vector = [0.0] * 1536
    vector[hash(marker) % 1536] = 1.0
    return vector


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as db:
        user = User(
            email=f"ansvec-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Answer Vector Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"ansvec-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.commit()

        from app.core.config import get_settings
        from app.integrations.vector import embeddings as emb_module

        get_settings().openai_api_key = "fake-key-for-test"
        original = emb_module.embed_texts

        async def fake_embed(texts):  # type: ignore[no-untyped-def]
            return [fake_vector(text) for text in texts]

        emb_module.embed_texts = fake_embed  # type: ignore[misc]
        try:
            stored = "Are you authorized to work in the EU?"
            created = await create_answer(
                db,
                user,
                question_text=stored,
                answer=True,
                answer_type="boolean",
                consent_to_reuse=True,
                source="application_answer",
            )
            from sqlalchemy import select

            from app.db.models import ApplicationAnswer

            row = await db.scalar(
                select(ApplicationAnswer).where(ApplicationAnswer.id == created.id)
            )
            _check(row is not None and row.embedding is not None, "answer must embed on create")
            _check(len(row.embedding) == 1536, "embedding must be 1536-dim")

            # Unconfirmed answers are still never reused via vectors.
            _check(
                await get_reusable_answer(db, str(user.id), stored) is None,
                "unconfirmed vector answer must not be reusable",
            )
            await confirm_answer(db, user, created.id)

            paraphrase = "Are you legally permitted to work in Europe?"
            token_score = question_similarity(stored, paraphrase)
            _check(
                token_score < 0.6,
                f"precondition: token similarity must miss ({token_score}), "
                "otherwise this check proves nothing",
            )
            hit = await get_reusable_answer(db, str(user.id), paraphrase)
            _check(hit is not None, "vector reuse must hit the paraphrase")
            _check(hit.id == created.id, "vector reuse must return the stored answer")
            _check(hit.use_count == 1, "use_count must increment on vector reuse")
            await db.commit()

            _check(
                await get_reusable_answer(
                    db, str(other.id), "Are you authorized to work in the EU?"
                )
                is None,
                "other user must not reuse via vectors",
            )
        finally:
            emb_module.embed_texts = original  # type: ignore[misc]

    print("answer vectors check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
