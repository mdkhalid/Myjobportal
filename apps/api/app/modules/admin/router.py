from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.admin.schemas import (
    AdminAgentRunDetailOut,
    AdminAgentRunOut,
    AdminBatchDetailOut,
    AdminBatchOut,
    AdminConsentOut,
    AdminFeedbackSummaryOut,
    AdminFlagOut,
    AdminGlobalPreferencesOut,
    AdminSourceCreate,
    AdminSourceOut,
    AdminSourcePatch,
    AdminUserOut,
    AdminUserPatchRequest,
    AuditLogOut,
    BreakGlassCreateRequest,
    BreakGlassGrantOut,
    BreakGlassMemoryOut,
    FeatureFlagPatchRequest,
)
from app.modules.admin.service import (
    create_break_glass,
    create_source,
    delete_source,
    get_admin_agent_run,
    get_admin_batch,
    get_break_glass_memory,
    get_feedback_summary,
    get_global_preferences,
    get_source,
    list_admin_agent_runs,
    list_admin_batches,
    list_admin_consents,
    list_audit_logs,
    list_break_glass,
    list_feature_flags,
    list_sources,
    patch_source,
    patch_user,
    revoke_break_glass,
    search_users,
    trigger_source_sync,
    update_feature_flag,
)
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/admin", tags=["admin"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/consents", response_model=list[AdminConsentOut])
async def list_admin_consents_endpoint(
    user_id: str | None = Query(default=None),
    scope: str | None = Query(default=None),
    adapter_id: str | None = Query(default=None),
    granted: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AdminConsentOut]:
    return await list_admin_consents(
        db,
        current_user,
        user_id=user_id,
        scope=scope,
        adapter_id=adapter_id,
        granted=granted,
        limit=limit,
    )


@router.get("/audit-logs", response_model=list[AuditLogOut])
async def list_audit_logs_endpoint(
    actor_id: str | None = Query(default=None),
    action: str | None = Query(default=None),
    entity: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AuditLogOut]:
    return await list_audit_logs(
        db,
        current_user,
        actor_id=actor_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        limit=limit,
    )


@router.get("/agent/runs", response_model=list[AdminAgentRunOut])
async def list_admin_agent_runs_endpoint(
    user_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AdminAgentRunOut]:
    return await list_admin_agent_runs(
        db, current_user, user_id=user_id, status=status, kind=kind, limit=limit
    )


@router.get("/agent/runs/{run_id}", response_model=AdminAgentRunDetailOut)
async def get_admin_agent_run_endpoint(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminAgentRunDetailOut:
    return await get_admin_agent_run(db, current_user, run_id)


@router.get("/batches", response_model=list[AdminBatchOut])
async def list_admin_batches_endpoint(
    user_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AdminBatchOut]:
    return await list_admin_batches(db, current_user, user_id=user_id, status=status, limit=limit)


@router.get("/batches/{batch_id}", response_model=AdminBatchDetailOut)
async def get_admin_batch_endpoint(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminBatchDetailOut:
    return await get_admin_batch(db, current_user, batch_id)

@router.get("/sources", response_model=list[AdminSourceOut])
async def list_sources_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AdminSourceOut]:
    return await list_sources(db, current_user)


@router.post("/sources", status_code=201, response_model=AdminSourceOut)
async def create_source_endpoint(
    payload: AdminSourceCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminSourceOut:
    return await create_source(
        db,
        current_user,
        name=payload.name,
        type=payload.type,
        enabled=payload.enabled,
        config=payload.config,
        ip=_client_ip(request),
    )


@router.get("/sources/{source_id}", response_model=AdminSourceOut)
async def get_source_endpoint(
    source_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminSourceOut:
    return await get_source(db, current_user, source_id)


@router.patch("/sources/{source_id}", response_model=AdminSourceOut)
async def patch_source_endpoint(
    source_id: str,
    payload: AdminSourcePatch,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminSourceOut:
    return await patch_source(
        db,
        current_user,
        source_id,
        name=payload.name,
        type=payload.type,
        enabled=payload.enabled,
        config=payload.config,
        ip=_client_ip(request),
    )


@router.delete("/sources/{source_id}", status_code=204)
async def delete_source_endpoint(
    source_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await delete_source(db, current_user, source_id, ip=_client_ip(request))


@router.post("/sources/{source_id}/sync")
async def sync_source_endpoint(
    source_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    return await trigger_source_sync(db, current_user, source_id, ip=_client_ip(request))


@router.get("/preferences/global", response_model=AdminGlobalPreferencesOut)
async def global_preferences_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminGlobalPreferencesOut:
    return await get_global_preferences(db, current_user)


@router.get("/feedback/summary", response_model=AdminFeedbackSummaryOut)
async def feedback_summary_endpoint(
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminFeedbackSummaryOut:
    return await get_feedback_summary(db, current_user, limit=limit)


@router.get("/flags", response_model=list[AdminFlagOut])
async def list_flags_endpoint(
    environment: str | None = Query(default=None, max_length=32),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AdminFlagOut]:
    return await list_feature_flags(db, current_user, environment=environment)


@router.patch("/flags/{key}", response_model=AdminFlagOut)
async def update_flag_endpoint(
    key: str,
    payload: FeatureFlagPatchRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminFlagOut:
    return await update_feature_flag(
        db,
        current_user,
        key,
        enabled=payload.enabled,
        environment=payload.environment,
        ip=_client_ip(request),
    )



@router.post("/break-glass", status_code=201, response_model=BreakGlassGrantOut)
async def create_break_glass_endpoint(
    payload: BreakGlassCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BreakGlassGrantOut:
    return await create_break_glass(
        db,
        current_user,
        user_id=payload.user_id,
        reason=payload.reason,
        ttl_minutes=payload.ttl_minutes,
        ip=_client_ip(request),
    )


@router.get("/break-glass", response_model=list[BreakGlassGrantOut])
async def list_break_glass_endpoint(
    user_id: str | None = Query(default=None),
    admin_id: str | None = Query(default=None),
    active_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[BreakGlassGrantOut]:
    return await list_break_glass(
        db,
        current_user,
        user_id=user_id,
        admin_id=admin_id,
        active_only=active_only,
        limit=limit,
    )


@router.post("/break-glass/{grant_id}/revoke", response_model=BreakGlassGrantOut)
async def revoke_break_glass_endpoint(
    grant_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BreakGlassGrantOut:
    return await revoke_break_glass(db, current_user, grant_id, ip=_client_ip(request))


@router.get("/users", response_model=list[AdminUserOut])
async def search_users_endpoint(
    request: Request,
    q: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AdminUserOut]:
    return await search_users(
        db, current_user, query=q, status=status, limit=limit, ip=_client_ip(request)
    )


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def patch_user_endpoint(
    user_id: str,
    payload: AdminUserPatchRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdminUserOut:
    return await patch_user(
        db,
        current_user,
        user_id,
        status=payload.status,
        email_verified=payload.email_verified,
        ip=_client_ip(request),
    )


@router.get("/users/{user_id}/memory", response_model=BreakGlassMemoryOut)
async def break_glass_memory_endpoint(
    user_id: str,
    request: Request,
    x_break_glass_grant: str | None = Header(default=None, alias="X-Break-Glass-Grant"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> BreakGlassMemoryOut:
    return await get_break_glass_memory(
        db,
        current_user,
        user_id=user_id,
        grant_id=x_break_glass_grant,
        ip=_client_ip(request),
    )
