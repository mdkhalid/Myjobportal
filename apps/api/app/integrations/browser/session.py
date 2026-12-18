"""Persistent browser sessions behind the live view (F-PORT-04).

A live-view session keeps one Playwright page open per apply attempt so a
human can complete OTP/CAPTCHA/ToS steps in the real portal while the API
streams back periodic screenshots (polling frames) and accepts a small set
of guarded inputs (canonical fills, same-domain navigation). Sensitive
values are never accepted by this API — the human types them into the
portal page itself through the live view, which is exactly why the session
must stay alive across requests.

Scope limits (honest): sessions live in this process's memory
(single-replica dev topology). A multi-replica deployment needs the
dedicated browser-pool service (Phase 3); until then the manager is
in-process, TTL-bounded (default 15 minutes), and one session per attempt.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from uuid import uuid4

from app.integrations.browser.driver import (
    BrowserPage,
    BrowserUnavailableError,
    DriverResult,
    assert_url_allowed,
    execute_apply,
    url_allowed,
)


@dataclass
class BrowserSession:
    id: str
    attempt_id: str
    user_id: str
    domain: str
    page: BrowserPage
    closer: Callable[[], Awaitable[None]]
    expires_at: datetime


class SessionProvider(Protocol):
    async def open(
        self, url: str, domain: str
    ) -> tuple[BrowserPage, Callable[[], Awaitable[None]]]: ...


def _now() -> datetime:
    return datetime.now(timezone.utc)


class BrowserSessionManager:
    """In-process registry of live-view sessions, one per apply attempt."""

    def __init__(self, provider: SessionProvider, *, ttl_seconds: int = 900) -> None:
        self._provider = provider
        self._ttl = timedelta(seconds=ttl_seconds)
        self._by_attempt: dict[str, BrowserSession] = {}

    def peek(self, attempt_id: str) -> BrowserSession | None:
        """Sync presence check (no expiry sweep; used for driver resolution)."""
        return self._by_attempt.get(attempt_id)

    async def create(
        self, *, attempt_id: str, user_id: str, url: str, domain: str
    ) -> BrowserSession:
        assert_url_allowed(url, domain)
        existing = self._by_attempt.pop(attempt_id, None)
        if existing is not None:
            await existing.closer()
        page, closer = await self._provider.open(url, domain)
        session = BrowserSession(
            id=str(uuid4()),
            attempt_id=attempt_id,
            user_id=user_id,
            domain=domain,
            page=page,
            closer=closer,
            expires_at=_now() + self._ttl,
        )
        self._by_attempt[attempt_id] = session
        return session

    async def get(self, attempt_id: str) -> BrowserSession | None:
        session = self._by_attempt.get(attempt_id)
        if session is None:
            return None
        if session.expires_at <= _now():
            await self.close(attempt_id)
            return None
        return session

    async def frame(self, attempt_id: str) -> bytes | None:
        session = await self.get(attempt_id)
        if session is None:
            return None
        return await session.page.screenshot()

    async def close(self, attempt_id: str) -> bool:
        session = self._by_attempt.pop(attempt_id, None)
        if session is None:
            return False
        try:
            await session.closer()
        except Exception:
            pass
        return True


class SessionBrowserDriver:
    """BrowserDriver that resumes execution on an existing live-view session page."""

    def __init__(self, manager: BrowserSessionManager, attempt_id: str) -> None:
        self._manager = manager
        self._attempt_id = attempt_id

    async def run_apply(
        self,
        *,
        url: str,
        domain: str,
        fields: dict[str, dict[str, Any]],
        submit: bool,
        storage_state: dict[str, Any] | None = None,
    ) -> DriverResult:
        # Live-view sessions already hold the authenticated browser state; do not
        # reload a stored state over the active page.
        _ = storage_state
        session = await self._manager.get(self._attempt_id)
        if session is None:
            raise BrowserUnavailableError("live-view session expired or was closed")
        return await execute_apply(
            session.page,
            url=url,
            domain=domain,
            fields=fields,
            submit=submit,
            navigate=False,
        )


class PlaywrightSessionProvider:
    """Opens a guarded Playwright page and keeps it alive for the session."""

    async def open(
        self, url: str, domain: str
    ) -> tuple[BrowserPage, Callable[[], Awaitable[None]]]:
        assert_url_allowed(url, domain)
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise BrowserUnavailableError(
                "playwright is not installed (install the `browser` extra)"
            ) from exc

        from app.core.config import get_settings
        from app.integrations.browser.driver import _PlaywrightPage

        timeout_ms = get_settings().browser_worker_timeout_seconds * 1000
        playwright = await async_playwright().start()
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(timeout=timeout_ms)

        async def _route_guard(route: Any) -> None:
            if url_allowed(route.request.url, domain):
                await route.continue_()
            else:
                await route.abort()

        await context.route("**/*", _route_guard)
        page = await context.new_page()
        adapter: BrowserPage = _PlaywrightPage(page)
        await adapter.goto(url)

        async def _closer() -> None:
            try:
                await context.close()
            finally:
                await browser.close()
                await playwright.stop()

        return adapter, _closer


_MANAGER: BrowserSessionManager | None = None


def get_live_view_manager() -> BrowserSessionManager | None:
    """Singleton manager when the worker tier is configured, else None."""
    global _MANAGER
    from app.core.config import get_settings

    if not get_settings().feature_browser_worker:
        return None
    try:
        import playwright  # noqa: F401
    except ImportError:
        return None
    if _MANAGER is None:
        _MANAGER = BrowserSessionManager(PlaywrightSessionProvider())
    return _MANAGER
