import asyncio
import sys
import uuid
from collections.abc import Awaitable, Callable
from uuid import uuid4

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_password
from app.db.models import (
    Application,
    EmploymentType,
    Job,
    ParseStatus,
    PortalAdapter,
    Resume,
    ResumeKind,
    User,
    UserProfile,
    UserRole,
    UserStatus,
)
from app.db.session import async_session_factory
from app.integrations.browser.driver import BrowserPage
from app.integrations.browser.session import BrowserSessionManager, SessionBrowserDriver
from app.modules.agent.apply_service import get_attempt, start_apply
from app.modules.agent.live_view import (
    close_live_view,
    create_live_view,
    get_live_view_frame,
    live_view_input,
)
from app.modules.batches.schemas import BatchCreateRequest, BatchSelection
from app.modules.batches.service import create_batch, start_batch
from app.modules.memory.service import sync_from_parsed_resume
from app.modules.portals.service import record_consent
from app.modules.resumes.parser import parse_resume_text


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


class FakePage:
    def __init__(self, text: str) -> None:
        self._text = text
        self._url = "about:blank"
        self.fills: list[tuple[list[str], str]] = []

    def set_text(self, text: str) -> None:
        self._text = text

    async def goto(self, url: str) -> None:
        self._url = url

    def url(self) -> str:
        return self._url

    async def text(self) -> str:
        return self._text

    async def fill_by_label(self, labels: list[str], value: str) -> bool:
        self.fills.append((labels, value))
        return True

    async def screenshot(self) -> bytes | None:
        return b"fake-frame-bytes"

    async def click_submit(self) -> bool:
        self._text = "Thank you for applying. Application submitted."
        return True

    async def wait_after_submit(self) -> None:
        return None


class FakeProvider:
    def __init__(self, page: FakePage) -> None:
        self.page = page

    async def open(
        self, url: str, domain: str
    ) -> tuple[BrowserPage, Callable[[], Awaitable[None]]]:
        await self.page.goto(url)

        async def closer() -> None:
            return None

        return self.page, closer  # type: ignore[return-value]


async def main() -> int:
    get_settings().feature_auto_apply = True
    suffix = uuid.uuid4().hex[:8]
    email = f"liveview-{suffix}@example.com"
    domain = f"live-{suffix}.example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Live View Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        other = User(
            email=f"liveview-other-{suffix}@example.com",
            password_hash=hash_password("correct-horse-battery"),
            full_name="Other User",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add_all([user, other])
        await db.flush()

        adapter = PortalAdapter(
            id=str(uuid4()),
            domain=domain,
            name="Reviewed ATS",
            version="1.0.0",
            status="active",
            capabilities=["apply", "guest_apply"],
            config={"tos_review_status": "reviewed"},
        )
        db.add(adapter)
        await db.flush()

        parsed = parse_resume_text(
            "Live View Tester\n"
            f"{email}\n"
            "Backend Engineer with Python FastAPI experience.\n"
            "Built APIs with FastAPI and PostgreSQL for six years.\n"
        )
        parsed["contact"]["phone"] = "+91 9000000000"
        parsed["contact"]["location"] = "Bengaluru"
        resume = Resume(
            user_id=user.id,
            kind=ResumeKind.master,
            title="cv.pdf",
            file_key=f"users/{user.id}/resumes/test/cv.pdf",
            file_mime="application/pdf",
            file_size=100,
            content_hash=uuid.uuid4().hex,
            parse_status=ParseStatus.parsed,
            parsed_json=parsed,
            version=1,
        )
        db.add(resume)
        await db.flush()
        db.add(UserProfile(user_id=user.id, skills=parsed.get("skills") or []))
        job = Job(
            title=f"Backend Engineer {suffix}",
            description="Build APIs with Python and FastAPI.",
            apply_url=f"https://{domain}/apply/{suffix}",
            canonical_url=f"https://{domain}/apply/{suffix}",
            content_hash=f"liveview-{suffix}",
            skills=["python", "fastapi"],
            employment_type=EmploymentType.full_time,
        )
        db.add(job)
        await db.commit()

        from app.db.models import MemorySource

        await sync_from_parsed_resume(
            db, str(user.id), parsed, source=MemorySource.user_edit, confirm=True
        )
        await record_consent(
            db,
            user,
            scope="auto_apply",
            version="2026-01",
            granted=True,
            adapter_id=str(adapter.id),
        )

        batch = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(mode="selected", job_ids=[str(job.id)]),
            ),
        )
        started = await start_batch(db, user, batch.id)
        _check(started.succeeded == 1, f"expected 1 generated, got {started.succeeded}")
        item = started.items[0]

        # Real run with no worker configured parks explicitly (existing behavior).
        parked = await start_apply(
            db, user, batch_id=batch.id, item_id=item.id, dry_run=False
        )
        _check(parked.stage == "awaiting_user", f"expected park, got {parked.stage}")
        _check(parked.error == "browser_worker_not_configured", f"park reason: {parked.error}")

        # Open a live-view session on a CAPTCHA page.
        page = FakePage("Please complete the CAPTCHA to continue")
        manager = BrowserSessionManager(FakeProvider(page))
        created = await create_live_view(db, user, parked.id, manager=manager)
        _check(created["status"] == "active", f"session must be active: {created}")
        _check(created["frame_url"].endswith("/live-view/frame"), "frame url shape")

        frame = await get_live_view_frame(db, user, parked.id, manager=manager)
        _check(frame == b"fake-frame-bytes", "frame must stream page screenshot")

        # Sensitive input is refused; canonical fill works; evil navigation blocked.
        try:
            await live_view_input(
                db,
                user,
                parked.id,
                action="fill",
                field="otp_code",
                value="123456",
                manager=manager,
            )
        except ApiError as exc:
            _check(exc.status_code == 422, f"expected 422 sensitive, got {exc.status_code}")
        else:
            _check(False, "sensitive live-view input must be refused")

        filled = await live_view_input(
            db, user, parked.id, action="fill", field="email", value=email, manager=manager
        )
        _check(filled["ok"] is True, "canonical fill must succeed")
        _check(filled["blocker"] == "captcha", "blocker still visible before human step")

        try:
            await live_view_input(
                db,
                user,
                parked.id,
                action="navigate",
                url="https://evil.example.com/x",
                manager=manager,
            )
        except ApiError as exc:
            _check(exc.status_code == 403, f"expected 403 egress, got {exc.status_code}")
        else:
            _check(False, "off-allowlist navigation must be blocked")

        # Cross-user session access is hidden.
        try:
            await get_live_view_frame(db, other, parked.id, manager=manager)
        except ApiError as exc:
            _check(exc.status_code == 404, f"expected 404 cross-user, got {exc.status_code}")
        else:
            _check(False, "cross-user frame must fail")

        # Human completes the CAPTCHA in the portal page; resume via session driver.
        page.set_text("Application form")
        session_driver = SessionBrowserDriver(manager, parked.id)
        resumed = await start_apply(
            db, user, batch_id=batch.id, item_id=item.id, dry_run=False, driver=session_driver
        )
        _check(resumed.stage == "submitted", f"session resume must submit, got {resumed.stage}")
        _check(resumed.evidence.get("submitted") is True, "resume must record submission")
        _check(
            bool(resumed.evidence.get("confirmation_hash")),
            "resume must record confirmation hash",
        )
        attempt_now = await get_attempt(db, user, parked.id)
        live_evidence = attempt_now.evidence.get("live_view") or {}
        recorded_inputs = live_evidence.get("inputs") or []
        _check(
            any(i.get("action") == "fill" and i.get("field") == "email" for i in recorded_inputs),
            f"fill input must be audited without values: {recorded_inputs}",
        )
        _check(
            all("value" not in i for i in recorded_inputs),
            "live-view input evidence must never store values",
        )

        # An application was created by the confirmed submission.
        from sqlalchemy import select

        application = await db.scalar(
            select(Application).where(
                Application.user_id == user.id, Application.job_id == job.id
            )
        )
        _check(application is not None, "submitted application must exist")

        await close_live_view(db, user, parked.id, manager=manager)
        try:
            await get_live_view_frame(db, user, parked.id, manager=manager)
        except ApiError as exc:
            _check(exc.status_code == 404, f"closed session must 404, got {exc.status_code}")
        else:
            _check(False, "frame after close must fail")

    print("live view check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
