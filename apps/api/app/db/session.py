from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()
engine = create_async_engine(_settings.database_url, pool_pre_ping=True)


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
                text("SELECT set_config('app.user_id', :uid, true)"), {"uid": str(user_id)}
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


async def set_user_context(session: AsyncSession, user_id: str) -> None:
    """Scope this session to a user for RLS (``SET LOCAL app.user_id``)."""
    session.info["app_user_id"] = str(user_id)
    await session.execute(
        text("SELECT set_config('app.user_id', :uid, true)"), {"uid": str(user_id)}
    )


async def get_db() -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session
