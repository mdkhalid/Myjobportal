"""Browser worker driver for allowlisted portal apply (F-PORT-02/04/05).

Execution is deliberately fail-closed:

- Egress guard: navigation (initial URL, redirects, and sub-resources) is
  restricted to the adapter domain (or its subdomains) over HTTPS. Anything
  else aborts the attempt before any field is touched.
- The driver fills only canonical fields with known provenance, skips
  sensitive fields outright, and stops at ``awaiting_user`` when the page
  presents OTP / CAPTCHA / password / ToS blocks. It never enters secrets.
- Submission counts as success only when an explicit confirmation pattern
  is detected afterwards; ambiguous outcomes fail as
  ``confirmation_not_detected`` instead of being reported as submitted.

The Playwright-backed driver is optional (``pip install ".[browser]"`` plus
``playwright install chromium``) and disabled unless
``FEATURE_BROWSER_WORKER=true``. ``execute_apply`` holds the shared logic and
is exercised in tests against a fake page, so the state machine does not
depend on a real browser or network.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

_SENSITIVE_HINTS = ("otp", "password", "passwd", "captcha", "secret", "token")
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

_BLOCKER_PATTERNS: tuple[tuple[str, str], ...] = (
    ("otp", r"verification code|security code|one[- ]time (pass|pin|code)|\botp\b"),
    ("captcha", r"captcha|recaptcha|hcaptcha|i'?m not a robot|are you a robot"),
    ("password", r"\bpassword\b"),
    ("tos", r"agree to (the )?(terms|tos)\b|terms of (service|use)"),
)

_CONFIRMATION_PATTERNS: tuple[str, ...] = (
    r"application (has been |was )?submitted",
    r"application received",
    r"successfully submitted",
    r"thank you for applying",
    r"application complete",
)

# Canonical field -> label candidates for the Playwright page adapter.
FIELD_LABELS: dict[str, list[str]] = {
    "full_name": ["full name", "name"],
    "email": ["email address", "email"],
    "phone": ["phone number", "phone", "telephone"],
    "location": ["location", "city"],
    "linkedin": ["linkedin"],
    "github": ["github"],
    "portfolio": ["portfolio", "website", "personal website"],
    "headline": ["headline", "title"],
    "summary": ["summary", "cover letter", "message"],
    "work_authorization": ["work authorization", "authorized to work", "work permit"],
}


class BrowserGuardError(Exception):
    """Raised when a URL violates the egress allowlist."""


class BrowserUnavailableError(Exception):
    """Raised when the optional Playwright dependency is not installed."""


@dataclass(frozen=True)
class DriverResult:
    outcome: str  # filled | awaiting_user | submitted | failed
    reason: str | None = None
    blocker: str | None = None
    confirmation_hash: str | None = None
    final_url: str | None = None
    screenshot: bytes | None = None
    steps: tuple[str, ...] = ()
    filled_fields: tuple[str, ...] = ()
    # Playwright storage_state captured after the run (cookies/origins). This is
    # sensitive session material and must only be persisted via the vault.
    storage_state: dict[str, Any] | None = None


@dataclass
class _ResultBuilder:
    steps: list[str] = field(default_factory=list)
    filled: list[str] = field(default_factory=list)


def _host_of(url: str) -> str | None:
    parsed = urlparse(url)
    host = parsed.hostname
    if not host:
        return None
    return host.lower().removesuffix(".").removeprefix("www.")


def url_allowed(url: str, allowed_domain: str) -> bool:
    """Egress rule: HTTPS (or local HTTP), no credentials, allowlisted host."""
    parsed = urlparse(url)
    if parsed.username or parsed.password:
        return False
    host = _host_of(url)
    if host is None:
        return False
    domain = allowed_domain.lower().removeprefix("www.")
    if host in _LOCAL_HOSTS:
        return parsed.scheme in ("http", "https")
    if parsed.scheme != "https":
        return False
    if parsed.port not in (None, 443):
        return False
    return host == domain or host.endswith(f".{domain}")


def assert_url_allowed(url: str, allowed_domain: str) -> None:
    if not url_allowed(url, allowed_domain):
        raise BrowserGuardError(f"URL outside allowlist {allowed_domain}: {url}")


def detect_blockers(text: str) -> list[str]:
    """Conservative page scan for human-handoff blocks. Pure."""
    lowered = text.lower()
    found: list[str] = []
    for name, pattern in _BLOCKER_PATTERNS:
        if re.search(pattern, lowered):
            found.append(name)
    return found


def detect_confirmation(text: str) -> str | None:
    """Return a hash of the matched confirmation snippet, or None. Pure."""
    lowered = " ".join(text.lower().split())
    for pattern in _CONFIRMATION_PATTERNS:
        match = re.search(pattern, lowered)
        if match:
            return hashlib.sha256(match.group(0).encode()).hexdigest()
    return None


def _is_sensitive(field_name: str) -> bool:
    lowered = field_name.lower()
    return any(hint in lowered for hint in _SENSITIVE_HINTS)


def _stringify(value: Any) -> str:
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    return str(value)


class BrowserPage(Protocol):
    async def goto(self, url: str) -> None: ...

    def url(self) -> str: ...

    async def text(self) -> str: ...

    async def fill_by_label(self, labels: list[str], value: str) -> bool: ...

    async def screenshot(self) -> bytes | None: ...

    async def click_submit(self) -> bool: ...

    async def wait_after_submit(self) -> None: ...


async def execute_apply(
    page: BrowserPage,
    *,
    url: str,
    domain: str,
    fields: dict[str, dict[str, Any]],
    submit: bool,
    navigate: bool = True,
) -> DriverResult:
    """Shared apply state machine over a BrowserPage. Fail-closed throughout.

    With ``navigate=False`` the page is already on a live-view session page
    (the user may have completed OTP/CAPTCHA there); navigation is skipped
    but the egress guard still validates the current URL.
    """
    builder = _ResultBuilder()
    assert_url_allowed(url, domain)
    if navigate:
        builder.steps.append("navigate")
        try:
            await page.goto(url)
        except Exception as exc:  # navigation failure: no fields were touched
            builder.steps.append(f"navigate_failed:{type(exc).__name__}")
            return DriverResult(
                outcome="failed",
                reason="navigation_failed",
                steps=tuple(builder.steps),
            )
    else:
        builder.steps.append("resume_session")
    try:
        assert_url_allowed(page.url(), domain)
    except BrowserGuardError:
        builder.steps.append("redirect_outside_allowlist")
        return DriverResult(
            outcome="failed",
            reason="redirect_outside_allowlist",
            final_url=page.url(),
            steps=tuple(builder.steps),
        )

    text = await page.text()
    blockers = detect_blockers(text)
    if blockers:
        builder.steps.append(f"blocked:{blockers[0]}")
        return DriverResult(
            outcome="awaiting_user",
            reason=blockers[0],
            blocker=blockers[0],
            final_url=page.url(),
            screenshot=await page.screenshot(),
            steps=tuple(builder.steps),
        )

    for name in sorted(fields):
        if _is_sensitive(name):
            builder.steps.append(f"skip_sensitive:{name}")
            continue
        labels = FIELD_LABELS.get(name, [name.replace("_", " ")])
        filled = await page.fill_by_label(labels, _stringify(fields[name].get("value")))
        builder.steps.append(f"{'filled' if filled else 'fill_failed'}:{name}")
        if filled:
            builder.filled.append(name)

    text = await page.text()
    blockers = detect_blockers(text)
    if blockers:
        builder.steps.append(f"blocked_after_fill:{blockers[0]}")
        return DriverResult(
            outcome="awaiting_user",
            reason=blockers[0],
            blocker=blockers[0],
            final_url=page.url(),
            screenshot=await page.screenshot(),
            steps=tuple(builder.steps),
            filled_fields=tuple(builder.filled),
        )

    if not submit:
        return DriverResult(
            outcome="filled",
            final_url=page.url(),
            screenshot=await page.screenshot(),
            steps=tuple(builder.steps),
            filled_fields=tuple(builder.filled),
        )

    builder.steps.append("submit")
    if not await page.click_submit():
        return DriverResult(
            outcome="failed",
            reason="submit_not_found",
            final_url=page.url(),
            screenshot=await page.screenshot(),
            steps=tuple(builder.steps),
            filled_fields=tuple(builder.filled),
        )
    await page.wait_after_submit()

    try:
        assert_url_allowed(page.url(), domain)
    except BrowserGuardError:
        builder.steps.append("post_submit_redirect_outside_allowlist")
        return DriverResult(
            outcome="failed",
            reason="confirmation_not_detected",
            final_url=page.url(),
            screenshot=await page.screenshot(),
            steps=tuple(builder.steps),
            filled_fields=tuple(builder.filled),
        )

    confirmation = detect_confirmation(await page.text())
    if confirmation is None:
        builder.steps.append("confirmation_not_detected")
        return DriverResult(
            outcome="failed",
            reason="confirmation_not_detected",
            final_url=page.url(),
            screenshot=await page.screenshot(),
            steps=tuple(builder.steps),
            filled_fields=tuple(builder.filled),
        )
    builder.steps.append("confirmed")
    return DriverResult(
        outcome="submitted",
        confirmation_hash=confirmation,
        final_url=page.url(),
        screenshot=await page.screenshot(),
        steps=tuple(builder.steps),
        filled_fields=tuple(builder.filled),
    )


class BrowserDriver(Protocol):
    async def run_apply(
        self,
        *,
        url: str,
        domain: str,
        fields: dict[str, dict[str, Any]],
        submit: bool,
        storage_state: dict[str, Any] | None = None,
    ) -> DriverResult: ...


class _PlaywrightPage:
    """Adapts a Playwright Page to the BrowserPage protocol."""

    def __init__(self, page: Any) -> None:
        self._page = page

    async def goto(self, url: str) -> None:
        await self._page.goto(url, wait_until="domcontentloaded")

    def url(self) -> str:
        return str(self._page.url)

    async def text(self) -> str:
        try:
            return str(await self._page.inner_text("body"))
        except Exception:
            return ""

    async def fill_by_label(self, labels: list[str], value: str) -> bool:
        for label in labels:
            try:
                await self._page.get_by_label(label, exact=False).first.fill(value)
                return True
            except Exception:
                continue
        return False

    async def screenshot(self) -> bytes | None:
        try:
            data: bytes = await self._page.screenshot()
            return data
        except Exception:
            return None

    async def click_submit(self) -> bool:
        try:
            await self._page.get_by_role(
                "button", name=re.compile(r"submit|apply", re.I)
            ).first.click(timeout=5000)
            return True
        except Exception:
            return False

    async def wait_after_submit(self) -> None:
        try:
            await self._page.wait_for_timeout(2000)
        except Exception:
            pass


def _normalize_storage_state(storage_state: dict[str, Any] | None) -> dict[str, Any] | None:
    """Accept a Playwright storage_state dict; reject malformed shapes."""
    if storage_state is None:
        return None
    if not isinstance(storage_state, dict):
        return None
    # Playwright accepts {"cookies": [...], "origins": [...]}.
    cookies = storage_state.get("cookies")
    origins = storage_state.get("origins")
    if cookies is None and origins is None:
        return None
    if cookies is not None and not isinstance(cookies, list):
        return None
    if origins is not None and not isinstance(origins, list):
        return None
    return storage_state


class PlaywrightBrowserDriver:
    """Real browser driver; requires the optional ``browser`` extra."""

    def __init__(self, *, timeout_seconds: int = 120) -> None:
        self._timeout_ms = timeout_seconds * 1000

    async def run_apply(
        self,
        *,
        url: str,
        domain: str,
        fields: dict[str, dict[str, Any]],
        submit: bool,
        storage_state: dict[str, Any] | None = None,
    ) -> DriverResult:
        assert_url_allowed(url, domain)
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise BrowserUnavailableError(
                "playwright is not installed (install the `browser` extra)"
            ) from exc

        normalized_state = _normalize_storage_state(storage_state)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            context = None
            try:
                context_kwargs: dict[str, Any] = {"timeout": self._timeout_ms}
                if normalized_state is not None:
                    context_kwargs["storage_state"] = normalized_state
                context = await browser.new_context(**context_kwargs)

                async def _route_guard(route: Any) -> None:
                    if url_allowed(route.request.url, domain):
                        await route.continue_()
                    else:
                        await route.abort()

                await context.route("**/*", _route_guard)
                page = await context.new_page()
                result = await execute_apply(
                    _PlaywrightPage(page), url=url, domain=domain, fields=fields, submit=submit
                )
                captured_state: dict[str, Any] | None = None
                try:
                    state = await context.storage_state()
                    if isinstance(state, dict):
                        captured_state = state
                except Exception:
                    captured_state = None
                return DriverResult(
                    outcome=result.outcome,
                    reason=result.reason,
                    blocker=result.blocker,
                    confirmation_hash=result.confirmation_hash,
                    final_url=result.final_url,
                    screenshot=result.screenshot,
                    steps=result.steps,
                    filled_fields=result.filled_fields,
                    storage_state=captured_state,
                )
            finally:
                if context is not None:
                    try:
                        await context.close()
                    except Exception:
                        pass
                await browser.close()


def get_browser_driver() -> BrowserDriver | None:
    """Configured driver, or None when the worker tier is disabled/unavailable."""
    from app.core.config import get_settings

    settings = get_settings()
    if not settings.feature_browser_worker:
        return None
    try:
        import playwright  # noqa: F401
    except ImportError:
        return None
    return PlaywrightBrowserDriver(
        timeout_seconds=settings.browser_worker_timeout_seconds
    )
