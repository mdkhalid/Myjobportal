from __future__ import annotations

import hashlib
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import ParseStatus, Resume, ResumeKind, TaskRun, TaskStatus, UserProfile
from app.db.session import set_user_context
from app.integrations.documents import extract_text
from app.integrations.storage import get_storage
from app.modules.memory.service import sync_from_parsed_resume
from app.modules.resumes.parser import parse_resume_text, resume_to_text

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_MIMES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def create_upload(
    db: AsyncSession,
    user_id: str,
    title: str | None,
    data: bytes,
    mime: str,
) -> tuple[Resume, str]:
    if mime not in ALLOWED_MIMES:
        raise ApiError(415, "UNSUPPORTED_FILE", "Only PDF and DOCX resumes are supported.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE", "Resume must be 10 MB or smaller.")
    if not data.strip():
        raise ApiError(422, "VALIDATION_ERROR", "Uploaded file is empty.")

    content_hash = _content_hash(data)
    existing = await db.scalar(
        select(Resume).where(
            Resume.user_id == user_id,
            Resume.content_hash == content_hash,
            Resume.kind == ResumeKind.master,
        )
    )
    if existing is not None:
        return existing, str(existing.id)

    resume_id = str(uuid4())
    safe_title = (title or "resume").replace("/", "_").replace("\\", "_")
    file_key = f"users/{user_id}/resumes/{resume_id}/{safe_title}"
    storage = get_storage()
    await storage.put(file_key, data)

    resume = Resume(
        id=resume_id,
        user_id=user_id,
        kind=ResumeKind.master,
        title=title or safe_title,
        file_key=file_key,
        file_mime=mime,
        file_size=len(data),
        content_hash=content_hash,
        parse_status=ParseStatus.pending,
        version=1,
    )
    db.add(resume)
    await db.flush()

    task = TaskRun(
        task_name="parse_resume",
        queue="default",
        status=TaskStatus.queued,
        payload={"resume_id": resume_id},
        user_id=user_id,
        correlation_id=resume_id,
    )
    db.add(task)
    await db.flush()
    await db.commit()
    return resume, str(task.id)


async def parse_resume_id(db: AsyncSession, resume_id: str) -> Resume:
    resume = await db.get(Resume, resume_id)
    if resume is None:
        raise ApiError(404, "NOT_FOUND", "Resume not found.")
    await set_user_context(db, str(resume.user_id))
    if resume.parse_status == ParseStatus.parsed and resume.parsed_json:
        return resume

    resume.parse_status = ParseStatus.parsing
    await db.commit()

    try:
        storage = get_storage()
        data = await storage.get(resume.file_key)
        text = extract_text(data, resume.file_mime)
        if not text.strip():
            raise ValueError("No text could be extracted from the resume.")
        deterministic = parse_resume_text(text)
        from app.modules.resumes.llm_parser import llm_parse_resume

        parsed, _llm_result = await llm_parse_resume(text, deterministic)
    except Exception as exc:
        resume.parse_status = ParseStatus.failed
        await db.commit()
        raise ApiError(502, "TASK_FAILED", f"Could not parse resume: {exc}") from exc

    # Embeddings (best-effort): failure leaves embedding NULL and matching
    # simply skips hybrid recall for this resume.
    from app.integrations.llm import embeddings_enabled
    from app.integrations.vector.embeddings import embed_resume_text

    resume.parsed_json = parsed
    if embeddings_enabled():
        try:
            resume.embedding = await embed_resume_text(parsed)
        except Exception:
            resume.embedding = None
    resume.parse_status = ParseStatus.parsed

    # Verified-fact store (Phase 2): parsed facts start unconfirmed; the
    # user's profile-confirm step (resume PATCH) confirms them.
    await sync_from_parsed_resume(db, str(resume.user_id), parsed)

    # Best-effort profile sync: fill empty fields from the parsed resume.
    profile = await db.get(UserProfile, resume.user_id)
    if profile is not None:
        contact = parsed.get("contact") or {}
        if not profile.headline and parsed.get("headline"):
            profile.headline = str(parsed["headline"])
        if not profile.summary and parsed.get("summary"):
            profile.summary = str(parsed["summary"])[:1000]
        if not profile.skills and parsed.get("skills"):
            raw_skills = parsed["skills"]
            profile.skills = [str(s) for s in raw_skills] if isinstance(raw_skills, list) else []
        if not profile.links and contact.get("links"):
            raw_links = contact["links"]
            profile.links = (
                {str(k): v for k, v in raw_links.items()} if isinstance(raw_links, dict) else {}
            )
        if contact.get("location") and not profile.location:
            profile.location = str(contact["location"])

    await db.commit()
    await db.refresh(resume)
    return resume


def resume_text_for_matching(parsed: dict[str, object] | None) -> str:
    if not parsed:
        return ""
    return resume_to_text(parsed)
