import asyncio
import sys
import uuid
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import (
    Application,
    BatchItem,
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
from app.integrations.browser.driver import DriverResult, execute_apply
from app.modules.agent.apply_service import start_apply
from app.modules.batches.schemas import BatchCreateRequest, BatchSelection
from app.modules.batches.service import create_batch, start_batch
from app.modules.memory.preferences import get_preferences
from app.modules.memory.service import sync_from_parsed_resume
from app.modules.portals.service import connect_portal, record_consent
from app.modules.resumes.parser import parse_resume_text


def _check(condition: bool, message: str) -> None:
    if not condition:
        print(message, file=sys.stderr)
        raise SystemExit(1)


class FakePage:
    def __init__(self, initial_text: str, after_submit_text: str) -> None:
        self._text = initial_text
        self._after = after_submit_text
        self._url = "about:blank"
        self.fills: list[tuple[list[str], str]] = []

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
        return b"fake-png-bytes"

    async def click_submit(self) -> bool:
        self._text = self._after
        return True

    async def wait_after_submit(self) -> None:
        return None


class ScriptedDriver:
    def __init__(
        self,
        initial_text: str,
        after_submit_text: str,
        *,
        storage_state: dict[str, Any] | None = None,
    ) -> None:
        self._initial = initial_text
        self._after = after_submit_text
        self.calls = 0
        self.last_storage_state: dict[str, Any] | None = None
        self.storage_state = storage_state

    async def run_apply(
        self,
        *,
        url: str,
        domain: str,
        fields: dict[str, dict[str, Any]],
        submit: bool,
        storage_state: dict[str, Any] | None = None,
    ) -> DriverResult:
        self.calls += 1
        self.last_storage_state = storage_state
        result = await execute_apply(
            FakePage(self._initial, self._after),
            url=url,
            domain=domain,
            fields=fields,
            submit=submit,
        )
        return DriverResult(
            outcome=result.outcome,
            reason=result.reason,
            blocker=result.blocker,
            confirmation_hash=result.confirmation_hash,
            final_url=result.final_url,
            screenshot=result.screenshot,
            steps=result.steps,
            filled_fields=result.filled_fields,
            storage_state=self.storage_state,
        )


def _job(suffix: str, label: str, domain: str) -> Job:
    return Job(
        title=f"Backend Engineer {label} {suffix}",
        description="Build APIs with Python and FastAPI. PostgreSQL required.",
        apply_url=f"https://{domain}/apply/{label}",
        canonical_url=f"https://{domain}/apply/{suffix}-{label}",
        content_hash=f"browser-{suffix}-{label}",
        skills=["python", "fastapi"],
    )


async def main() -> int:
    get_settings().feature_auto_apply = True
    suffix = uuid.uuid4().hex[:8]
    email = f"browser-{suffix}@example.com"
    reviewed_domain = f"reviewed-{suffix}.example.com"
    unreviewed_domain = f"unreviewed-{suffix}.example.com"
    async with async_session_factory() as db:
        user = User(
            email=email,
            password_hash=hash_password("correct-horse-battery"),
            full_name="Browser Tester",
            role=UserRole.user,
            status=UserStatus.active,
        )
        db.add(user)
        await db.flush()

        reviewed = PortalAdapter(
            id=str(uuid4()),
            domain=reviewed_domain,
            name="Reviewed ATS",
            version="1.0.0",
            status="active",
            capabilities=["apply", "guest_apply"],
            config={"tos_review_status": "reviewed"},
        )
        unreviewed = PortalAdapter(
            id=str(uuid4()),
            domain=unreviewed_domain,
            name="Unreviewed ATS",
            version="1.0.0",
            status="active",
            capabilities=["apply", "guest_apply"],
            config={"tos_review_status": "not_recorded"},
        )
        db.add_all([reviewed, unreviewed])
        await db.flush()

        parsed = parse_resume_text(
            "Browser Tester\n"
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
        jobs = {
            "submit": _job(suffix, "submit", reviewed_domain),
            "captcha": _job(suffix, "captcha", reviewed_domain),
            "noworker": _job(suffix, "noworker", reviewed_domain),
            "unreviewed": _job(suffix, "unreviewed", unreviewed_domain),
        }
        db.add_all(jobs.values())
        await db.commit()

        from app.db.models import MemorySource

        await sync_from_parsed_resume(
            db, str(user.id), parsed, source=MemorySource.user_edit, confirm=True
        )
        for adapter in (reviewed, unreviewed):
            await record_consent(
                db,
                user,
                scope="auto_apply",
                version="2026-01",
                granted=True,
                adapter_id=str(adapter.id),
            )
        await connect_portal(db, user, str(reviewed.id), consent_version="2026-01")

        batch = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(
                    mode="selected", job_ids=[str(job.id) for job in jobs.values()]
                ),
            ),
        )
        started = await start_batch(db, user, batch.id)
        _check(started.succeeded == 4, f"expected 4 generated, got {started.succeeded}")
        items = {item.job_id: item for item in started.items}

        # Happy path: reviewed + consented + driver -> submitted with evidence.
        stored_state = {
            "cookies": [
                {"name": "sid", "value": "v1", "domain": reviewed_domain, "path": "/"},
            ],
            "origins": [],
        }
        driver = ScriptedDriver(
            "Job application form",
            "Thank you for applying. Application submitted.",
            storage_state=stored_state,
        )
        submitted = await start_apply(
            db,
            user,
            batch_id=batch.id,
            item_id=items[str(jobs["submit"].id)].id,
            dry_run=False,
            driver=driver,
        )
        _check(driver.calls == 1, "driver must run exactly once")
        _check(submitted.stage == "submitted", f"expected submitted, got {submitted.stage}")
        _check(submitted.evidence.get("submitted") is True, "evidence must record submit")
        _check(
            bool(submitted.evidence.get("confirmation_hash")),
            "confirmation hash must be recorded",
        )
        browser_ev = submitted.evidence.get("browser") or {}
        _check(browser_ev.get("outcome") == "submitted", f"browser evidence: {browser_ev}")
        _check(browser_ev.get("session_reused") is False, "first run has no stored session")
        _check(submitted.evidence.get("session_saved") is True, "session must be saved to vault")
        _check(driver.last_storage_state is None, "driver should not receive missing session")
        _check(
            str(browser_ev.get("screenshot_key") or "").endswith(".png"),
            "screenshot evidence must be stored",
        )
        application = await db.scalar(
            select(Application).where(
                Application.user_id == user.id, Application.job_id == jobs["submit"].id
            )
        )
        _check(application is not None, "submitted application must be recorded")
        _check(
            str(application.status.value) == "submitted"
            and str(application.method.value) == "auto",
            "application must be submitted via auto",
        )
        item_row = await db.get(BatchItem, items[str(jobs["submit"].id)].id)
        _check(item_row.application_id == str(application.id), "item links application")
        prefs = await get_preferences(db, user)
        _check(prefs["signal_count"] >= 1, "applied signal must be learned")

        # Blocker page: CAPTCHA parks at awaiting_user, nothing submitted.
        captcha_driver = ScriptedDriver(
            "Please complete the CAPTCHA", "Application submitted."
        )
        parked = await start_apply(
            db,
            user,
            batch_id=batch.id,
            item_id=items[str(jobs["captcha"].id)].id,
            dry_run=False,
            driver=captcha_driver,
        )
        _check(parked.stage == "awaiting_user", f"captcha must park, got {parked.stage}")
        _check(
            (parked.evidence.get("browser") or {}).get("blocker") == "captcha",
            "blocker must be recorded",
        )
        captcha_app = await db.scalar(
            select(Application).where(
                Application.user_id == user.id, Application.job_id == jobs["captcha"].id
            )
        )
        _check(captcha_app is None, "blocked attempt must not create an application")

        # Unreviewed adapter: checklist blocks before the driver ever runs.
        unreviewed_driver = ScriptedDriver(
            "Job application form", "Application submitted."
        )
        blocked = await start_apply(
            db,
            user,
            batch_id=batch.id,
            item_id=items[str(jobs["unreviewed"].id)].id,
            dry_run=False,
            driver=unreviewed_driver,
        )
        _check(blocked.stage == "failed", "unreviewed adapter must fail checklist")
        _check(
            "adapter_tos_not_reviewed" in (blocked.error or ""),
            f"block must name ToS gate: {blocked.error}",
        )
        _check(unreviewed_driver.calls == 0, "driver must not run for unreviewed adapter")

        # No worker configured: park explicitly, never fake a submission.
        noworker = await start_apply(
            db,
            user,
            batch_id=batch.id,
            item_id=items[str(jobs["noworker"].id)].id,
            dry_run=False,
        )
        _check(noworker.stage == "awaiting_user", "no-worker run must park")
        _check(
            noworker.error == "browser_worker_not_configured",
            f"park reason must be explicit: {noworker.error}",
        )
        _check(
            noworker.evidence.get("submitted") is False,
            "no-worker run must not claim submission",
        )

        # Session reuse: a saved vault session is loaded and passed to the driver.
        reuse_job = _job(suffix, "reuse", reviewed_domain)
        db.add(reuse_job)
        await db.commit()
        batch2 = await create_batch(
            db,
            user,
            BatchCreateRequest(
                resume_id=str(resume.id),
                selection=BatchSelection(mode="selected", job_ids=[str(reuse_job.id)]),
            ),
        )
        started2 = await start_batch(db, user, batch2.id)
        reuse_item = started2.items[0]
        from app.modules.portals.service import load_portal_session, save_portal_session

        await save_portal_session(
            db,
            user,
            str(reviewed.id),
            session_data={
                "cookies": [
                    {
                        "name": "sid",
                        "value": "reused",
                        "domain": reviewed_domain,
                        "path": "/",
                    }
                ],
                "origins": [],
            },
            ttl_seconds=3600,
        )
        reuse_driver = ScriptedDriver(
            "Job application form",
            "Thank you for applying. Application submitted.",
            storage_state={
                "cookies": [
                    {
                        "name": "sid",
                        "value": "refreshed",
                        "domain": reviewed_domain,
                        "path": "/",
                    }
                ],
                "origins": [],
            },
        )
        reused = await start_apply(
            db,
            user,
            batch_id=batch2.id,
            item_id=reuse_item.id,
            dry_run=False,
            driver=reuse_driver,
        )
        _check(reused.stage == "submitted", f"reused run should submit, got {reused.stage}")
        _check(
            isinstance(reuse_driver.last_storage_state, dict)
            and (reuse_driver.last_storage_state.get("cookies") or [{}])[0].get("value")
            == "reused",
            f"driver must receive stored session: {reuse_driver.last_storage_state}",
        )
        _check(
            (reused.evidence.get("browser") or {}).get("session_reused") is True,
            "evidence must record session reuse",
        )
        loaded = await load_portal_session(db, user_id=str(user.id), adapter_id=str(reviewed.id))
        _check(
            isinstance(loaded, dict)
            and (loaded.get("cookies") or [{}])[0].get("value") == "refreshed",
            "refreshed session must be saved back to vault",
        )

    print("browser check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
