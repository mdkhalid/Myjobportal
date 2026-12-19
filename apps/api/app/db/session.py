from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()

# --- PgBouncer / read-replica configuration ---

# Primary (write) engine
_primary_engine = create_async_engine(_settings.database_url, pool_pre_ping=True)

# Read-replica engine (optional; falls back to primary)
if _settings.database_url_read:
    _replica_engine = create_async_engine(_settings.database_url_read, pool_pre_ping=True, isolation_level="READ COMMITTED")
else:
    _replica_engine = None

# PgBouncer wrapper (optional; when pgbouncer_dsn is set, primary engine
# is created via psycopg through PgBouncer; otherwise use native asyncpg)
_pgbouncer_dsn = _settings.pgbouncer_dsn
if _pgbouncer_dsn:
    # When PgBouncer is configured, we still create the asyncpg engine but
    # the DSN is available for middleware/wrappers; for now we keep the
    # native engine and document that PgBouncer sits in front.
    pass


def _is_write_operation(session_type: str | None) -> bool:
    """Determine if a session type is for write operations.

    'write' -> primary database (with PgBouncer if configured).
    'read' -> read replica if available, otherwise primary.
    """
    return session_type != "read"


async def get_db(
    session_type: str = "write",
) -> AsyncIterator[AsyncSession]:
    """Get a database session, optionally routed to read replica.

    Args:
        session_type: "write" (primary/database with PgBouncer) or "read"
            (read replica if configured, otherwise primary).

    Yields:
        AsyncSession scoped for the current connection.
    """
    if session_type == "read":
        engine = _replica_engine or _primary_engine
    else:
        engine = _primary_engine

    async_session_factory = async_sessionmaker(
        engine, expire_on_commit=False, class_=ScopedAsyncSession
    )

    async with async_session_factory() as session:
        yield session


async def set_user_context(session: AsyncSession, user_id: str) -> None:
    """Scope this session to a user for RLS (``SET LOCAL app.user_id``)."""
    session.info["app_user_id"] = str(user_id)
    await session.execute(
        text("SELECT set_config('app.user_id', :uid, true)"), {"uid": str(user_id)}
    )


#
# Convenience: request-scoped generator (kept for backward compat)
#
async def get_write_db() -> AsyncIterator[AsyncSession]:
    """Alias for get_db(session_type='write') — primary database session."""
    async for session in get_db("write"):
        yield session


async def get_read_db() -> AsyncIterator[AsyncSession]:
    """Alias for get_db(session_type='read') — read replica session."""
    async for session in get_db("read"):
        yield session
