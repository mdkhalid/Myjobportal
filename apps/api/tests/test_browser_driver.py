import asyncio

import pytest

from app.integrations.browser.driver import (
    BrowserGuardError,
    assert_url_allowed,
    detect_blockers,
    detect_confirmation,
    execute_apply,
    url_allowed,
)

FIELDS = {
    "full_name": {"value": "Ada Lovelace", "source": "fact:contact.name"},
    "email": {"value": "ada@example.com", "source": "fact:contact.email"},
    "phone": {"value": "+100", "source": "handoff"},
}


class FakePage:
    def __init__(
        self,
        *,
        initial_text: str = "Job application form. Full name Email Phone",
        after_submit_text: str = "Thank you for applying. Application submitted.",
        goto_url: str | None = None,
        submit_found: bool = True,
    ) -> None:
        self._text = initial_text
        self._after_submit_text = after_submit_text
        self._goto_url = goto_url
        self._submit_found = submit_found
        self._url = "about:blank"
        self.fills: list[tuple[list[str], str]] = []
        self.submitted = False

    async def goto(self, url: str) -> None:
        self._url = self._goto_url or url

    def url(self) -> str:
        return self._url

    async def text(self) -> str:
        return self._text

    async def fill_by_label(self, labels: list[str], value: str) -> bool:
        self.fills.append((labels, value))
        return True

    async def screenshot(self) -> bytes | None:
        return b"fake-png-bytes"

    async def click_submit(self) -> bool:
        self.submitted = True
        self._text = self._after_submit_text
        return self._submit_found

    async def wait_after_submit(self) -> None:
        return None


def test_url_allowed_rules() -> None:
    assert url_allowed("https://greenhouse.io/jobs/1", "greenhouse.io")
    assert url_allowed("https://boards.greenhouse.io/jobs/1", "greenhouse.io")
    assert url_allowed("https://www.greenhouse.io/jobs/1", "greenhouse.io")
    assert not url_allowed("https://greenhouse.io.evil.example/jobs/1", "greenhouse.io")
    assert not url_allowed("https://evil.example/jobs/1", "greenhouse.io")
    assert not url_allowed("http://greenhouse.io/jobs/1", "greenhouse.io")
    assert not url_allowed("https://user:pass@greenhouse.io/jobs/1", "greenhouse.io")
    assert not url_allowed("https://greenhouse.io:8443/jobs/1", "greenhouse.io")
    assert url_allowed("http://localhost:9999/apply", "localhost")


def test_assert_url_allowed_raises() -> None:
    with pytest.raises(BrowserGuardError):
        assert_url_allowed("https://evil.example/apply", "greenhouse.io")


def test_detect_blockers() -> None:
    assert detect_blockers("Enter the verification code we sent you") == ["otp"]
    assert "captcha" in detect_blockers("Please complete the CAPTCHA")
    assert "password" in detect_blockers("Enter your password to continue")
    assert "tos" in detect_blockers("You must agree to the terms of service")
    assert detect_blockers("A perfectly ordinary application form") == []


def test_detect_confirmation_requires_explicit_text() -> None:
    first = detect_confirmation("Your application has been submitted. Reference 42.")
    assert first is not None
    assert first == detect_confirmation("Your application has been submitted. Reference 42.")
    assert detect_confirmation("Thanks! We will be in touch soon.") is None
    assert detect_confirmation("") is None


def test_execute_apply_submits_with_confirmation() -> None:
    page = FakePage()
    result = asyncio.run(
        execute_apply(
            page,
            url="https://boards.greenhouse.io/jobs/1",
            domain="greenhouse.io",
            fields=FIELDS,
            submit=True,
        )
    )
    assert result.outcome == "submitted"
    assert result.confirmation_hash
    assert set(result.filled_fields) == {"full_name", "email", "phone"}
    assert result.screenshot == b"fake-png-bytes"
    assert page.submitted


def test_execute_apply_ambiguous_confirmation_fails_closed() -> None:
    page = FakePage(after_submit_text="Thanks! We will be in touch soon.")
    result = asyncio.run(
        execute_apply(
            page, url="https://greenhouse.io/jobs/1", domain="greenhouse.io",
            fields=FIELDS, submit=True,
        )
    )
    assert result.outcome == "failed"
    assert result.reason == "confirmation_not_detected"


def test_execute_apply_blocker_parks_without_filling() -> None:
    page = FakePage(initial_text="Please solve the captcha to continue")
    result = asyncio.run(
        execute_apply(
            page, url="https://greenhouse.io/jobs/1", domain="greenhouse.io",
            fields=FIELDS, submit=True,
        )
    )
    assert result.outcome == "awaiting_user"
    assert result.blocker == "captcha"
    assert page.fills == []
    assert not page.submitted


def test_execute_apply_skips_sensitive_fields() -> None:
    page = FakePage()
    fields = {**FIELDS, "otp_code": {"value": "123456", "source": "handoff"}}
    result = asyncio.run(
        execute_apply(
            page, url="https://greenhouse.io/jobs/1", domain="greenhouse.io",
            fields=fields, submit=True,
        )
    )
    assert result.outcome == "submitted"
    assert "skip_sensitive:otp_code" in result.steps
    assert all(value != "123456" for _, value in page.fills)


def test_execute_apply_redirect_outside_allowlist_aborts() -> None:
    page = FakePage(goto_url="https://evil.example/phish")
    result = asyncio.run(
        execute_apply(
            page, url="https://greenhouse.io/jobs/1", domain="greenhouse.io",
            fields=FIELDS, submit=True,
        )
    )
    assert result.outcome == "failed"
    assert result.reason == "redirect_outside_allowlist"
    assert page.fills == []


def test_execute_apply_submit_not_found_fails() -> None:
    page = FakePage(submit_found=False)
    result = asyncio.run(
        execute_apply(
            page, url="https://greenhouse.io/jobs/1", domain="greenhouse.io",
            fields=FIELDS, submit=True,
        )
    )
    assert result.outcome == "failed"
    assert result.reason == "submit_not_found"
