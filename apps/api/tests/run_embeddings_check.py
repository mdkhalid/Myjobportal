import asyncio
import hashlib
import sys
import uuid

from app.core.security import hash_password
from app.db.models import (
    Job,
    ParseStatus,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.integrations.vector.embeddings import embed_resume_text
from app.integrations.vector import get_vector_store


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


def hash_vector(text: str) -> list[float]:
    values = []
    for i in range(1536):
        digest = hashlib.sha256(f"{text}:{i}".encode()).digest()
        values.append(int.from_bytes(digest[:4], "little") / 2**32)
    return values


async def main() -> int:
    suffix = uuid.uuid4().hex[:8]
    email = f"embed-{suffix}@example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Embed Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()

        parsed = {
            "contact": {"name": "Embed Tester", "email": email},
            "summary": "Backend engineer with Python FastAPI PostgreSQL.",
            "skills": ["python", "fastapi"],
            "experience": [],
        }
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
        job = Job(
            title="Python Backend Engineer",
            description="Build APIs with Python, FastAPI and PostgreSQL.",
            apply_url=f"https://example.com/apply/{suffix}",
            canonical_url=f"https://example.com/apply/{suffix}",
            content_hash=f"embed-{suffix}",
            skills=["python", "fastapi"],
        )
        db.add_all([resume, job, UserProfile(user_id=user.id, skills=["python"])])
        await db.flush()

        from app.integrations.vector import embeddings as emb_module
        from app.core.config import get_settings

        settings = get_settings()
        settings.openai_api_key = "fake-key-for-test"  # enables embeddings_enabled()

        original = emb_module.embed_texts

        async def fake_embed(texts):  # type: ignore[no-untyped-def]
            return [hash_vector(text) for text in texts]

        emb_module.embed_texts = fake_embed  # type: ignore[misc]
        try:
            from app.modules.resumes.parser import resume_to_text

            resume_vector = await embed_resume_text(parsed)
            _check(
                resume_vector == hash_vector(resume_to_text(parsed)),
                "resume embedding must come from the provider",
            )
            job_vectors = await emb_module.embed_texts(
                [f"{job.title} {job.description}"]
            )
        finally:
            emb_module.embed_texts = original  # type: ignore[misc]

        resume.embedding = resume_vector
        job.embedding = job_vectors[0]
        await db.commit()

        store = get_vector_store(db)
        similar = await store.similar_jobs(embedding=resume_vector, limit=20)
        _check(
            any(row["job_id"] == str(job.id) for row in similar),
            f"similar_jobs must return the seeded job, got {similar[:3]}",
        )
        nearest = next(row for row in similar if row["job_id"] == str(job.id))
        _check(
            0.0 <= nearest["similarity"] <= 1.0,
            f"similarity out of range: {nearest['similarity']}",
        )

    print("embeddings check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
