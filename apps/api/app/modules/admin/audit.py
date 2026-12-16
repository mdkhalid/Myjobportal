"""Append-only admin audit recording (F-ADM-07).

Leaf module: imports only models/errors so any admin write path (portals,
usage quotas, task replay, break-glass) can record an audit row in its own
transaction without import cycles. ``audit_logs`` is append-only at the
grant level for the app role (see migration phase2_012).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog


async def record_audit(
    db: AsyncSession,
    *,
    actor_id: str | None,
    action: str,
    entity: str,
    entity_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    ip: str | None = None,
    commit: bool = False,
) -> AuditLog:
    """Append one audit row. Flushes by default; commits only if asked."""
    row = AuditLog(
        actor_id=str(actor_id) if actor_id else None,
        action=action,
        entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        audit_metadata=dict(metadata or {}),
        ip=ip,
    )
    db.add(row)
    if commit:
        await db.commit()
        await db.refresh(row)
    else:
        await db.flush()
    return row
