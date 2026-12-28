from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_settings = get_settings()


def _async_dsn(dsn: str) -> str:
    """Normalize a configured DSN to an asyncpg URL for create_async_engine."""
    for prefix in (
        "postgresql+psycopg://",
        "postgresql+psycopg2://",
        "postgresql+asyncpg://",
    ):
        if dsn.startswith(prefix):
            return "postgresql+asyncpg://" + dsn[len(prefix) :]
    if dsn.startswith("postgresql://"):
        return "postgresql+asyncpg://" + dsn[len("postgresql://") :]
    return dsn


def _create_engine(dsn: str, *, external_pool: bool) -> AsyncEngine:
    """Create an engine, disabling the local pool when PgBouncer owns pooling."""
    options: dict[str, object] = {"pool_pre_ping": True}
    if external_pool:
        options["poolclass"] = NullPool
    return create_async_engine(_async_dsn(dsn), **options)


def write_dsn() -> str:
    """Resolve the write DSN: PgBouncer > app-role DSN > owner DSN.

    ``database_url_app`` (F-MEM-05 cutover) connects as the non-owner
    ``myjobportal_app`` role so RLS policies enforce. Pure given settings;
    exercised by tests without opening connections.
    """
    if _settings.pgbouncer_dsn:
        return _settings.pgbouncer_dsn
    if _settings.database_url_app:
        return _settings.database_url_app
    return _settings.database_url


def read_dsn() -> str:
    """Resolve the read DSN: replica > app-role DSN > write DSN."""
    if _settings.database_url_read:
        return _settings.database_url_read
    return write_dsn()


_pgbouncer_enabled = bool(_settings.pgbouncer_dsn)

# Write engine: PgBouncer DSN wins when configured, otherwise the app-role
# DSN (cutover) or the owner DSN.
engine = _create_engine(
    write_dsn(),
    external_pool=_pgbouncer_enabled,
)

# Read replica engine: falls back to the write engine when no replica is set.
read_engine = (
    _create_engine(_settings.database_url_read, external_pool=False)
    if _settings.database_url_read
    else engine
)


class ScopedAsyncSession(AsyncSession):
    """AsyncSession that maintains the RLS ``app.user_id`` setting (F-MEM-05).

    ``set_config(..., is_local=true)`` lasts only for the current
    transaction, and this codebase commits frequently (sometimes mid-
    request). The scoped user id is therefore remembered on the session
    and re-applied after every commit/rollback, so repository code keeps
    running under the same tenant context. Sessions without a scoped user
    (global/worker reads) are unaffected: table owners bypass RLS until
    the deployment connects as the non-owner app role (see migration
    phase2_010 notes).
    """

    async def _reapply_user_context(self) -> None:
        user_id = self.info.get("app_user_id")
        if user_id:
            await self.execute(
                text("SELECT set_config('app.user_id', :uid, true)"),
                {"uid": str(user_id)},
            )

    async def commit(self) -> None:
        await super().commit()
        await self._reapply_user_context()

    async def rollback(self) -> None:
        await super().rollback()
        await self._reapply_user_context()


async_session_factory = async_sessionmaker(
    engine, expire_on_commit=False, class_=ScopedAsyncSession
)
read_session_factory = async_sessionmaker(
    read_engine, expire_on_commit=False, class_=ScopedAsyncSession
)


async def set_user_context(session: AsyncSession, user_id: str) -> None:
    """Scope this session to a user for RLS (``SET LOCAL app.user_id``)."""
    session.info["app_user_id"] = str(user_id)
    await session.execute(
        text("SELECT set_config('app.user_id', :uid, true)"), {"uid": str(user_id)}
    )


async def get_db() -> AsyncIterator[AsyncSession]:
    """Yield a write session (primary, via PgBouncer when configured)."""
    async with async_session_factory() as session:
        yield session


async def get_write_db() -> AsyncIterator[AsyncSession]:
    """Alias for :func:`get_db`, kept for explicit read/write call sites."""
    async for session in get_db():
        yield session


async def get_read_db() -> AsyncIterator[AsyncSession]:
    """Yield a read session (replica when configured, otherwise primary)."""
    async with read_session_factory() as session:
        yield session
