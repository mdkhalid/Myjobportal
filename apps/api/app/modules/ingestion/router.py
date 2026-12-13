from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import User, UserRole
from app.db.session import get_db
from app.modules.ingestion.registry import list_adapter_names
from app.modules.ingestion.service import ingest_source
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.get("/sources")
async def list_sources_endpoint() -> dict[str, object]:
    return {"items": list_adapter_names()}


@router.post("/sources/{source_name}/sync")
async def sync_source_endpoint(
    source_name: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    if not (current_user.role == UserRole.admin or str(current_user.role) == "admin"):
        raise ApiError(403, "FORBIDDEN", "Admin role required to sync sources.")
    result = await ingest_source(db, source_name)
    return {"source": source_name, **result}
