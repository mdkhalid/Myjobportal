from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import MemorySource, ParseStatus, Resume, ResumeKind, User
from app.db.session import get_db
from app.integrations.documents import sniff_mime
from app.integrations.storage import get_storage
from app.modules.memory.service import sync_from_parsed_resume
from app.modules.resumes.schemas import ResumeOut, ResumePatch
from app.modules.resumes.service import create_upload, parse_resume_id
from app.modules.users.router import get_current_user_obj, get_read_db_for_current_user

router = APIRouter(prefix="/resumes", tags=["resumes"])


def _status_value(value: object) -> str:
    return value.value if isinstance(value, ParseStatus) else str(value)


def _kind_value(value: object) -> str:
    return value.value if isinstance(value, ResumeKind) else str(value)


def _resume_out(resume: Resume) -> ResumeOut:
    parsed = resume.parsed_json if isinstance(resume.parsed_json, dict) else None
    confidence: dict[str, object] | None = None
    if parsed and isinstance(parsed.get("confidence"), dict):
        raw_confidence = parsed["confidence"]
        if isinstance(raw_confidence, dict):
            confidence = {str(k): v for k, v in raw_confidence.items()}
    return ResumeOut(
        id=str(resume.id),
        kind=_kind_value(resume.kind),
        title=resume.title,
        parse_status=_status_value(resume.parse_status),
        parsed=parsed,
        confidence=confidence,
        version=int(resume.version or 1),
        created_at=resume.created_at.isoformat() if resume.created_at else None,
    )


async def _owned_resume(db: AsyncSession, user_id: str, resume_id: str) -> Resume:
    resume = await db.get(Resume, resume_id)
    if resume is None or str(resume.user_id) != user_id:
        raise ApiError(404, "NOT_FOUND", "Resume not found.")
    return resume


@router.post("", status_code=202)
async def upload_resume_endpoint(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, str]:
    data = await file.read()
    mime = sniff_mime(data) or file.content_type or ""
    resume, task_id = await create_upload(
        db, str(current_user.id), title or file.filename, data, mime
    )
    # Phase 1 runs parsing inline when no worker is attached; ARQ task is still recorded.
    try:
        await parse_resume_id(db, str(resume.id))
    except ApiError:
        raise
    return {"resume_id": str(resume.id), "task_id": task_id, "status": "queued"}


@router.get("", response_model=list[ResumeOut])
async def list_resumes_endpoint(
    kind: str | None = None,
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> list[ResumeOut]:
    stmt = (
        select(Resume).where(Resume.user_id == current_user.id).order_by(Resume.created_at.desc())
    )
    if kind:
        try:
            stmt = stmt.where(Resume.kind == ResumeKind(kind))
        except ValueError:
            pass
    rows = (await db.scalars(stmt)).all()
    return [_resume_out(r) for r in rows]


@router.get("/{resume_id}", response_model=ResumeOut)
async def get_resume_endpoint(
    resume_id: str,
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> ResumeOut:
    resume = await _owned_resume(db, str(current_user.id), resume_id)
    return _resume_out(resume)


@router.patch("/{resume_id}", response_model=ResumeOut)
async def patch_resume_endpoint(
    resume_id: str,
    payload: ResumePatch,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ResumeOut:
    resume = await _owned_resume(db, str(current_user.id), resume_id)
    merged = dict(resume.parsed_json or {})
    merged.update(payload.parsed)
    resume.parsed_json = merged
    resume.version = int(resume.version or 1) + 1
    # Saving corrections is the user confirming the parsed facts.
    await sync_from_parsed_resume(
        db, str(current_user.id), merged, source=MemorySource.user_edit, confirm=True
    )
    await db.commit()
    await db.refresh(resume)
    return _resume_out(resume)


@router.delete("/{resume_id}", status_code=204)
async def delete_resume_endpoint(
    resume_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    resume = await _owned_resume(db, str(current_user.id), resume_id)
    storage = get_storage()
    try:
        await storage.delete(resume.file_key)
    except Exception:
        pass
    await db.delete(resume)
    await db.commit()


@router.get("/{resume_id}/download")
async def download_resume_endpoint(
    resume_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    resume = await _owned_resume(db, str(current_user.id), resume_id)
    storage = get_storage()
    url = await storage.signed_url(resume.file_key)
    return {"url": url, "expires_in": 900}
