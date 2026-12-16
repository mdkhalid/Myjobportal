from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.memory.export import (
    download_export,
    get_export_status,
    request_memory_export,
)
from app.modules.memory.preferences import (
    forget_preferences,
    get_preferences,
    set_learning_enabled,
)
from app.modules.memory.schemas import (
    AnswerCreateRequest,
    AnswerListOut,
    AnswerOut,
    AnswerPatchRequest,
    ExportCreatedOut,
    ExportStatusOut,
    FactCreateRequest,
    FactListOut,
    FactOut,
    FactPatchRequest,
    ForgetRequest,
    PreferencesOut,
    PreferenceToggleRequest,
    ProvenanceOut,
    SyncOut,
    SyncRequest,
)
from app.modules.memory.service import (
    confirm_answer,
    confirm_fact,
    create_answer,
    create_fact,
    forget_answer,
    forget_entity,
    forget_fact,
    get_provenance,
    list_answers,
    list_facts,
    sync_facts_from_resume,
    update_answer,
    update_fact,
)
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("/facts", response_model=FactListOut)
async def list_facts_endpoint(
    kind: str | None = Query(default=None),
    confirmed_only: bool = Query(default=False),
    include_superseded: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> FactListOut:
    items = await list_facts(
        db,
        current_user,
        kind=kind,
        confirmed_only=confirmed_only,
        include_superseded=include_superseded,
        limit=limit,
    )
    return FactListOut(items=items)


@router.post("/facts", status_code=201, response_model=FactOut)
async def create_fact_endpoint(
    payload: FactCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> FactOut:
    return await create_fact(
        db,
        current_user,
        kind=payload.kind,
        fact_key=payload.fact_key,
        value=payload.value,
        source=payload.source,
        confidence=payload.confidence,
    )


@router.post("/facts/sync", response_model=SyncOut)
async def sync_facts_endpoint(
    payload: SyncRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> SyncOut:
    return await sync_facts_from_resume(db, current_user, resume_id=payload.resume_id)


@router.patch("/facts/{fact_id}", response_model=FactOut)
async def patch_fact_endpoint(
    fact_id: str,
    payload: FactPatchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> FactOut:
    return await update_fact(db, current_user, fact_id, payload.model_dump(exclude_unset=True))


@router.post("/facts/{fact_id}/confirm", response_model=FactOut)
async def confirm_fact_endpoint(
    fact_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> FactOut:
    return await confirm_fact(db, current_user, fact_id)


@router.delete("/facts/{fact_id}", status_code=204)
async def delete_fact_endpoint(
    fact_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await forget_fact(db, current_user, fact_id)


@router.get("/answers", response_model=AnswerListOut)
async def list_answers_endpoint(
    q: str | None = Query(default=None),
    confirmed_only: bool = Query(default=False),
    consent_only: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AnswerListOut:
    items = await list_answers(
        db,
        current_user,
        query=q,
        confirmed_only=confirmed_only,
        consent_only=consent_only,
        limit=limit,
    )
    return AnswerListOut(items=items)


@router.post("/answers", status_code=201, response_model=AnswerOut)
async def create_answer_endpoint(
    payload: AnswerCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AnswerOut:
    return await create_answer(
        db,
        current_user,
        question_text=payload.question_text,
        answer=payload.answer,
        answer_type=payload.answer_type,
        consent_to_reuse=payload.consent_to_reuse,
        source=payload.source,
    )


@router.post("/answers/{answer_id}/confirm", response_model=AnswerOut)
async def confirm_answer_endpoint(
    answer_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AnswerOut:
    return await confirm_answer(db, current_user, answer_id)


@router.patch("/answers/{answer_id}", response_model=AnswerOut)
async def patch_answer_endpoint(
    answer_id: str,
    payload: AnswerPatchRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AnswerOut:
    return await update_answer(db, current_user, answer_id, payload.model_dump(exclude_unset=True))


@router.delete("/answers/{answer_id}", status_code=204)
async def delete_answer_endpoint(
    answer_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await forget_answer(db, current_user, answer_id)


@router.get("/preferences", response_model=PreferencesOut)
async def get_preferences_endpoint(
    signals_limit: int = Query(default=20, ge=0, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> PreferencesOut:
    data = await get_preferences(db, current_user, signals_limit=signals_limit)
    return PreferencesOut(**data)


@router.post("/preferences/toggle", response_model=PreferencesOut)
async def toggle_preferences_endpoint(
    payload: PreferenceToggleRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> PreferencesOut:
    data = await set_learning_enabled(db, current_user, payload.enabled)
    return PreferencesOut(**data)


@router.delete("/preferences", status_code=204)
async def forget_preferences_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await forget_preferences(db, current_user)


@router.post("/forget", status_code=204)
async def forget_endpoint(
    payload: ForgetRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await forget_entity(db, current_user, payload.entity, payload.id)


@router.get("/provenance/{entity}/{entity_id}", response_model=ProvenanceOut)
async def provenance_endpoint(
    entity: str,
    entity_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ProvenanceOut:
    return await get_provenance(db, current_user, entity, entity_id)


@router.post("/export", status_code=202, response_model=ExportCreatedOut)
async def export_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ExportCreatedOut:
    # Async export (F-MEM-04): creates the task and executes it inline
    # (house pattern); poll GET /export/{task_id} for the outcome.
    task = await request_memory_export(db, current_user)
    status = task.status.value if hasattr(task.status, "value") else str(task.status)
    return ExportCreatedOut(task_id=str(task.id), status=status)


@router.get("/export/{task_id}", response_model=ExportStatusOut)
async def export_status_endpoint(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ExportStatusOut:
    data = await get_export_status(db, current_user, task_id)
    return ExportStatusOut(**data)


@router.get("/export/{task_id}/download")
async def export_download_endpoint(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> Response:
    data, file_name = await download_export(db, current_user, task_id)
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "no-store",
        },
    )
