from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Generation, User
from app.db.session import get_db
from app.integrations.storage import get_storage
from app.modules.generation.schemas import GenerationCreateRequest, GenerationOut
from app.modules.generation.service import (
    diff_for_generation,
    get_generation,
    list_generations,
    request_generation,
)
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/generations", tags=["generations"])


def _enum_str(value: object) -> str:
    inner = getattr(value, "value", value)
    return str(inner)


def _out(generation: Generation) -> GenerationOut:
    return GenerationOut(
        id=str(generation.id),
        type=_enum_str(generation.type),
        status=_enum_str(generation.status),
        job_id=str(generation.job_id),
        resume_id=str(generation.resume_id),
        result=generation.output_json if isinstance(generation.output_json, dict) else None,
        validation=generation.validation if isinstance(generation.validation, dict) else None,
        pdf_available=bool(generation.pdf_key),
        style=str(getattr(generation, "style", None) or "classic"),
        prompt_version=str(generation.prompt_version),
        model=str(generation.model) if generation.model else None,
        error=generation.error,
        created_at=generation.created_at.isoformat() if generation.created_at else None,
        completed_at=generation.completed_at.isoformat() if generation.completed_at else None,
    )


@router.post("", status_code=202)
async def create_generation_endpoint(
    payload: GenerationCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    generation = await request_generation(
        db,
        current_user,
        job_id=payload.job_id,
        resume_id=payload.resume_id,
        gen_type=payload.type,
        style=payload.style,
    )
    return {
        "generation_id": str(generation.id),
        "task_id": str(generation.id),
        "status": generation.status.value,
    }


@router.get("", response_model=list[GenerationOut])
async def list_generations_endpoint(
    job_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[GenerationOut]:
    rows = await list_generations(db, str(current_user.id), job_id=job_id, limit=limit)
    return [_out(r) for r in rows]


@router.get("/{generation_id}", response_model=GenerationOut)
async def get_generation_endpoint(
    generation_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> GenerationOut:
    generation = await get_generation(db, str(current_user.id), generation_id)
    return _out(generation)


@router.get("/{generation_id}/download")
async def download_generation_endpoint(
    generation_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    generation = await get_generation(db, str(current_user.id), generation_id)
    if not generation.pdf_key:
        return {"url": None, "expires_in": 900}
    storage = get_storage()
    url = await storage.signed_url(generation.pdf_key)
    return {"url": url, "expires_in": 900}


@router.get("/{generation_id}/diff")
async def diff_generation_endpoint(
    generation_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    return await diff_for_generation(db, str(current_user.id), generation_id)
