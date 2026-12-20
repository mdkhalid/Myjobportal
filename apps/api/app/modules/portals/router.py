from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_db
from app.modules.portals.schemas import (
    AdapterAdminOut,
    AdapterAdminPatchRequest,
    ConnectOut,
    ConnectRequest,
    ConsentCreateRequest,
    ConsentOut,
    PortalAccountOut,
    PortalOut,
)
from app.modules.portals.service import (
    connect_portal,
    list_accounts,
    list_adapters_admin,
    list_consents,
    list_portals,
    record_consent,
    revoke_portal,
    run_adapter_canary,
    set_adapter_status,
)
from app.modules.users.router import get_current_user_obj, get_read_db_for_current_user

router = APIRouter(prefix="/portals", tags=["portals"])
consents_router = APIRouter(prefix="/consents", tags=["consents"])
admin_router = APIRouter(prefix="/admin/portals", tags=["admin"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("", response_model=list[PortalOut])
async def list_portals_endpoint(
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> list[PortalOut]:
    return await list_portals(db, current_user)


@router.get("/accounts", response_model=list[PortalAccountOut])
async def list_accounts_endpoint(
    db: AsyncSession = Depends(get_read_db_for_current_user),
    current_user: User = Depends(get_current_user_obj),
) -> list[PortalAccountOut]:
    return await list_accounts(db, current_user)


@router.post("/{adapter_id}/connect", status_code=202, response_model=ConnectOut)
async def connect_portal_endpoint(
    adapter_id: str,
    payload: ConnectRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ConnectOut:
    return await connect_portal(
        db,
        current_user,
        adapter_id,
        mode=payload.mode,
        consent_version=payload.consent_version,
        account_creation_consent_version=payload.account_creation_consent_version,
        login_identifier=payload.login_identifier,
        ip=_client_ip(request),
    )


@router.delete("/{adapter_id}", status_code=204)
async def revoke_portal_endpoint(
    adapter_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> None:
    await revoke_portal(db, current_user, adapter_id, ip=_client_ip(request))


@consents_router.post("", status_code=201, response_model=ConsentOut)
async def create_consent_endpoint(
    payload: ConsentCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> ConsentOut:
    consent = await record_consent(
        db,
        current_user,
        scope=payload.scope,
        version=payload.version,
        granted=payload.granted,
        adapter_id=payload.adapter_id,
        ip=_client_ip(request),
    )
    types = payload.scope
    return ConsentOut(
        id=str(consent.id),
        scope=types,
        adapter_id=str(consent.adapter_id) if consent.adapter_id else None,
        granted=bool(consent.granted),
        version=consent.version,
        created_at=consent.created_at.isoformat() if consent.created_at else None,
    )


@consents_router.get("", response_model=list[ConsentOut])
async def list_consents_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[ConsentOut]:
    return await list_consents(db, current_user)


@admin_router.get("", response_model=list[AdapterAdminOut])
async def list_adapters_admin_endpoint(
    window_days: int = Query(default=30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> list[AdapterAdminOut]:
    # Adapter listing may seed missing adapters, so it stays on the primary.
    return await list_adapters_admin(db, current_user, window_days=window_days)


@admin_router.patch("/{adapter_id}", response_model=AdapterAdminOut)
async def patch_adapter_endpoint(
    adapter_id: str,
    payload: AdapterAdminPatchRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdapterAdminOut:
    return await set_adapter_status(
        db, current_user, adapter_id, payload.status, ip=_client_ip(request)
    )


@admin_router.post("/{adapter_id}/canary", response_model=AdapterAdminOut)
async def run_adapter_canary_endpoint(
    adapter_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> AdapterAdminOut:
    return await run_adapter_canary(
        db, current_user, adapter_id, ip=_client_ip(request)
    )
