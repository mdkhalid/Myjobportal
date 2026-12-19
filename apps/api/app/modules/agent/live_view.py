"""Live-view sessions for apply attempts (F-PORT-04).

The user completes OTP/CAPTCHA/ToS steps inside a persistent guarded
browser session; this API streams screenshots (polling frames) and accepts
only canonical non-sensitive fills or same-domain navigation. Sensitive
values are refused here exactly as in the handoff endpoint — they are
typed into the portal page itself by the human, never through this API.

Resuming after the human step reuses the normal attempt flow: the session
driver resolves ahead of a fresh worker launch in ``start_apply`` /
``handoff`` (see ``apply_service._resolve_driver``), so portal session
state (cookies, verified OTP) is preserved.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import ApplyAttempt, Job, User
from app.integrations.browser.driver import (
    FIELD_LABELS,
    BrowserGuardError,
    assert_url_allowed,
    detect_blockers,
)
from app.integrations.browser.session import BrowserSessionManager, get_live_view_manager
from app.modules.agent.apply_service import SENSITIVE_FIELD_HINTS, _evidence, _stage_value
from app.modules.feature_flags.service import get_environment_flag
from app.modules.portals.service import has_consent, normalize_domain, require_enabled_adapter


def _manager(injected: BrowserSessionManager | None) -> BrowserSessionManager:
    manager = injected if injected is not None else get_live_view_manager()
    if manager is None:
        raise ApiError(
            503,
            "BROWSER_WORKER_NOT_CONFIGURED",
            "Live view is not configured (enable FEATURE_BROWSER_WORKER with the browser extra).",
        )
    return manager


async def _owned_attempt(db: AsyncSession, user: User, attempt_id: str) -> ApplyAttempt:
    attempt = await db.scalar(
        select(ApplyAttempt).where(
            ApplyAttempt.id == attempt_id, ApplyAttempt.user_id == user.id
        )
    )
    if attempt is None:
        raise ApiError(404, "NOT_FOUND", "Apply attempt not found.")
    return attempt


def _is_sensitive(field: str) -> bool:
    lowered = field.lower()
    return any(hint in lowered for hint in SENSITIVE_FIELD_HINTS)


async def _record_input(
    db: AsyncSession, attempt: ApplyAttempt, entry: dict[str, Any]
) -> None:
    evidence = _evidence(attempt)
    live = dict(evidence.get("live_view") or {})
    inputs = list(live.get("inputs") or [])
    inputs.append(entry)
    live["inputs"] = inputs[-50:]
    evidence["live_view"] = live
    attempt.evidence = evidence


async def create_live_view(
    db: AsyncSession,
    user: User,
    attempt_id: str,
    *,
    manager: BrowserSessionManager | None = None,
) -> dict[str, Any]:
    attempt = await _owned_attempt(db, user, attempt_id)
    if _stage_value(attempt.stage) == "submitted":
        raise ApiError(409, "INVALID_STATE", "This attempt was already submitted.")
    job = await db.get(Job, str(attempt.job_id))
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found.")
    domain = normalize_domain(job.apply_url)
    adapter = await require_enabled_adapter(db, domain)
    tos_status = str(dict(adapter.config or {}).get("tos_review_status") or "")
    if tos_status != "reviewed":
        raise ApiError(
            403,
            "ADAPTER_TOS_NOT_REVIEWED",
            "Live view requires a ToS-reviewed adapter.",
        )
    if not await has_consent(db, str(user.id), "auto_apply", str(adapter.id)):
        raise ApiError(409, "CONSENT_REQUIRED", "Record auto_apply consent first.")
    if not await get_environment_flag(db, "auto_apply"):
        raise ApiError(
            409, "AUTO_APPLY_DISABLED", "Auto-apply is disabled by feature flag."
        )

    resolved = _manager(manager)
    session = await resolved.create(
        attempt_id=str(attempt.id),
        user_id=str(user.id),
        url=job.apply_url,
        domain=domain,
    )
    evidence = _evidence(attempt)
    evidence["live_view"] = {
        "session_id": session.id,
        "status": "active",
        "domain": domain,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": session.expires_at.isoformat(),
        "inputs": [],
    }
    attempt.evidence = evidence
    await db.commit()
    return {
        "attempt_id": str(attempt.id),
        "session_id": session.id,
        "status": "active",
        "expires_at": session.expires_at.isoformat(),
        "frame_url": f"/api/v1/agent/apply/attempts/{attempt.id}/live-view/frame",
    }


async def get_live_view_frame(
    db: AsyncSession,
    user: User,
    attempt_id: str,
    *,
    manager: BrowserSessionManager | None = None,
) -> bytes:
    attempt = await _owned_attempt(db, user, attempt_id)
    resolved = _manager(manager)
    frame = await resolved.frame(str(attempt.id))
    if frame is None:
        raise ApiError(404, "NOT_FOUND", "No active live-view session for this attempt.")
    return frame


async def live_view_input(
    db: AsyncSession,
    user: User,
    attempt_id: str,
    *,
    action: str,
    field: str | None = None,
    value: str | None = None,
    url: str | None = None,
    manager: BrowserSessionManager | None = None,
) -> dict[str, Any]:
    attempt = await _owned_attempt(db, user, attempt_id)
    resolved = _manager(manager)
    session = await resolved.get(str(attempt.id))
    if session is None or session.user_id != str(user.id):
        raise ApiError(404, "NOT_FOUND", "No active live-view session for this attempt.")

    if action == "fill":
        if not field or value is None:
            raise ApiError(422, "VALIDATION_ERROR", "fill requires field and value.")
        if _is_sensitive(field):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Sensitive values are entered in the portal page itself, never through this API.",
            )
        labels = FIELD_LABELS.get(field, [field.replace("_", " ")])
        ok = await session.page.fill_by_label(labels, value)
        await _record_input(db, attempt, {"action": "fill", "field": field, "ok": ok})
    elif action == "navigate":
        if not url:
            raise ApiError(422, "VALIDATION_ERROR", "navigate requires url.")
        try:
            assert_url_allowed(url, session.domain)
        except BrowserGuardError as exc:
            raise ApiError(403, "PORTAL_NOT_ALLOWLISTED", str(exc)) from exc
        await session.page.goto(url)
        ok = True
        await _record_input(db, attempt, {"action": "navigate", "ok": True})
    else:
        raise ApiError(422, "VALIDATION_ERROR", f"Unsupported live-view action: {action}")

    await db.commit()
    blockers = detect_blockers(await session.page.text())
    return {
        "action": action,
        "ok": ok,
        "final_url": session.page.url(),
        "blocker": blockers[0] if blockers else None,
    }


async def close_live_view(
    db: AsyncSession,
    user: User,
    attempt_id: str,
    *,
    manager: BrowserSessionManager | None = None,
) -> None:
    attempt = await _owned_attempt(db, user, attempt_id)
    resolved = _manager(manager)
    await resolved.close(str(attempt.id))
    evidence = _evidence(attempt)
    live = dict(evidence.get("live_view") or {})
    live["status"] = "closed"
    live["closed_at"] = datetime.now(timezone.utc).isoformat()
    evidence["live_view"] = live
    attempt.evidence = evidence
    await db.commit()
