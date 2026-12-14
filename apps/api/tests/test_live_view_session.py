import asyncio

from app.integrations.browser.session import BrowserSessionManager, SessionBrowserDriver


class FakePage:
    def __init__(self, text: str = "Application form") -> None:
        self._text = text
        self._url = "about:blank"
        self.goto_calls: list[str] = []
        self.fills: list[tuple[list[str], str]] = []

    async def goto(self, url: str) -> None:
        self.goto_calls.append(url)
        self._url = url

    def url(self) -> str:
        return self._url

    async def text(self) -> str:
        return self._text

    def set_text(self, text: str) -> None:
        self._text = text

    async def fill_by_label(self, labels: list[str], value: str) -> bool:
        self.fills.append((labels, value))
        return True

    async def screenshot(self) -> bytes | None:
        return b"fake-frame"

    async def click_submit(self) -> bool:
        self._text = "Thank you for applying. Application submitted."
        return True

    async def wait_after_submit(self) -> None:
        return None


class FakeProvider:
    def __init__(self, page: FakePage) -> None:
        self.page = page
        self.closed = 0

    async def open(self, url: str, domain: str):
        await self.page.goto(url)
        page = self.page

        async def closer() -> None:
            self.closed += 1

        return page, closer


def _manager(page: FakePage, ttl: int = 900) -> tuple[BrowserSessionManager, FakeProvider]:
    provider = FakeProvider(page)
    return BrowserSessionManager(provider, ttl_seconds=ttl), provider


def test_manager_create_frame_peek_and_close() -> None:
    page = FakePage()
    manager, provider = _manager(page)

    async def scenario() -> None:
        session = await manager.create(
            attempt_id="attempt-1",
            user_id="user-1",
            url="https://greenhouse.io/jobs/1",
            domain="greenhouse.io",
        )
        assert manager.peek("attempt-1") is session
        assert await manager.frame("attempt-1") == b"fake-frame"
        assert await manager.close("attempt-1") is True
        assert await manager.close("attempt-1") is False
        assert provider.closed == 1
        assert await manager.frame("attempt-1") is None

    asyncio.run(scenario())


def test_manager_create_replaces_existing_session() -> None:
    page = FakePage()
    manager, provider = _manager(page)

    async def scenario() -> None:
        first = await manager.create(
            attempt_id="a1", user_id="u1", url="https://greenhouse.io/1", domain="greenhouse.io"
        )
        second = await manager.create(
            attempt_id="a1", user_id="u1", url="https://greenhouse.io/2", domain="greenhouse.io"
        )
        assert first.id != second.id
        assert provider.closed == 1
        assert manager.peek("a1") is second

    asyncio.run(scenario())


def test_manager_expiry_closes_session() -> None:
    page = FakePage()
    manager, provider = _manager(page, ttl=-1)

    async def scenario() -> None:
        await manager.create(
            attempt_id="a1", user_id="u1", url="https://greenhouse.io/1", domain="greenhouse.io"
        )
        assert await manager.get("a1") is None
        assert provider.closed == 1

    asyncio.run(scenario())


def test_session_driver_resumes_without_navigating() -> None:
    page = FakePage(text="Application form")
    manager, _provider = _manager(page)

    async def scenario() -> None:
        await manager.create(
            attempt_id="a1",
            user_id="u1",
            url="https://greenhouse.io/jobs/1",
            domain="greenhouse.io",
        )
        page.goto_calls.clear()
        driver = SessionBrowserDriver(manager, "a1")
        result = await driver.run_apply(
            url="https://greenhouse.io/jobs/1",
            domain="greenhouse.io",
            fields={"email": {"value": "ada@example.com", "source": "fact:contact.email"}},
            submit=True,
        )
        assert result.outcome == "submitted"
        assert page.goto_calls == []  # resume: no fresh navigation, session state kept
        assert "resume_session" in result.steps

    asyncio.run(scenario())
