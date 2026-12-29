from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.models import (
    Application,
    ApplicationEvent,
    AppMethod,
    AppStatus,
    Generation,
    Job,
    Match,
    MatchStatus,
    Resume,
    User,
)
from app.modules.applications.schemas import ApplicationOut
from app.modules.jobs.service import _card
from app.modules.usage.service import enforce_application_quota

ALLOWED_TRANSITIONS: dict[AppStatus, set[AppStatus]] = {
    AppStatus.draft: {
        AppStatus.ready,
        AppStatus.submitted,
        AppStatus.withdrawn,
        AppStatus.killed,
    },
    AppStatus.ready: {AppStatus.submitted, AppStatus.withdrawn, AppStatus.killed},
    AppStatus.submitted: {
        AppStatus.interview,
        AppStatus.rejected,
        AppStatus.withdrawn,
        AppStatus.killed,
    },
    AppStatus.interview: {
        AppStatus.offer,
        AppStatus.rejected,
        AppStatus.withdrawn,
        AppStatus.killed,
    },
    AppStatus.offer: set(),
    AppStatus.rejected: set(),
    AppStatus.withdrawn: set(),
    AppStatus.killed: set(),  # terminal: no transitions out of the kill switch
}


def _status_value(value: object) -> str:
    return value.value if isinstance(value, AppStatus) else str(value)


def _method_value(value: object) -> str:
    return value.value if isinstance(value, AppMethod) else str(value)


async def _job_for(db: AsyncSession, job_id: str) -> Job:
    job = await db.scalar(select(Job).where(Job.id == job_id).options(selectinload(Job.company)))
    if job is None:
        job = await db.get(Job, job_id)
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found.")
    return job


def _app_out(app: Application, job: Job | None) -> ApplicationOut:
    return ApplicationOut(
        id=str(app.id),
        job=_card(job, set()) if job else None,
        resume_id=str(app.resume_id) if app.resume_id else None,
        generation_id=str(app.generation_id) if app.generation_id else None,
        status=_status_value(app.status),
        method=_method_value(app.method),
        applied_at=app.applied_at.isoformat() if app.applied_at else None,
        killed_at=app.killed_at.isoformat() if app.killed_at else None,
        notes=app.notes,
        next_action_at=app.next_action_at.isoformat() if app.next_action_at else None,
        created_at=app.created_at.isoformat() if app.created_at else None,
        updated_at=app.updated_at.isoformat() if app.updated_at else None,
    )


async def create_application(
    db: AsyncSession,
    user: User,
    *,
    job_id: str,
    resume_id: str | None,
    generation_id: str | None,
    method: str,
    notes: str,
) -> Application:
    job = await _job_for(db, job_id)
    existing = await db.scalar(
        select(Application).where(Application.user_id == user.id, Application.job_id == job_id)
    )
    if existing is not None:
        return existing

    if resume_id:
        resume = await db.get(Resume, resume_id)
        if resume is None or str(resume.user_id) != str(user.id):
            raise ApiError(404, "NOT_FOUND", "Resume not found.")
    if generation_id:
        generation = await db.get(Generation, generation_id)
        if generation is None or str(generation.user_id) != str(user.id):
            raise ApiError(404, "NOT_FOUND", "Generation not found.")

    try:
        parsed_method = AppMethod(method)
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", f"Invalid method: {method}") from exc

    await enforce_application_quota(db, user)

    now = datetime.now(timezone.utc)
    status = (
        AppStatus.submitted
        if parsed_method in (AppMethod.manual, AppMethod.assisted)
        else AppStatus.draft
    )
    app = Application(
        user_id=user.id,
        job_id=job.id,
        resume_id=resume_id,
        generation_id=generation_id,
        status=status,
        method=parsed_method,
        applied_at=now if status == AppStatus.submitted else None,
        notes=notes or None,
    )
    db.add(app)
    await db.flush()
    db.add(
        ApplicationEvent(application_id=app.id, type="created", payload={"status": status.value})
    )
    if status == AppStatus.submitted:
        db.add(
            ApplicationEvent(
                application_id=app.id, type="submitted", payload={"method": parsed_method.value}
            )
        )

    match = await db.scalar(select(Match).where(Match.user_id == user.id, Match.job_id == job_id))
    if match is not None:
        match.status = MatchStatus.applied

    await db.commit()
    await db.refresh(app)
    return app


async def list_applications(
    db: AsyncSession,
    user: User,
    *,
    status: str | None = None,
    limit: int = 50,
) -> list[ApplicationOut]:
    stmt = (
        select(Application, Job)
        .join(Job, Application.job_id == Job.id)
        .where(Application.user_id == user.id)
        .options(selectinload(Job.company))
        .order_by(Application.updated_at.desc())
        .limit(limit)
    )
    if status:
        try:
            stmt = stmt.where(Application.status == AppStatus(status))
        except ValueError:
            pass
    rows = (await db.execute(stmt)).all()
    return [_app_out(app, job) for app, job in rows]


async def get_application(db: AsyncSession, user: User, application_id: str) -> ApplicationOut:
    row = (
        await db.execute(
            select(Application, Job)
            .join(Job, Application.job_id == Job.id)
            .where(Application.id == application_id, Application.user_id == user.id)
            .options(selectinload(Job.company))
        )
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Application not found.")
    app, job = row
    return _app_out(app, job)


async def update_application(
    db: AsyncSession,
    user: User,
    application_id: str,
    *,
    status: str | None,
    note: str | None,
    next_action_at: str | None,
    notes: str | None,
) -> ApplicationOut:
    app = await db.get(Application, application_id)
    if app is None or str(app.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Application not found.")

    if status:
        try:
            new_status = AppStatus(status)
        except ValueError as exc:
            raise ApiError(422, "VALIDATION_ERROR", f"Invalid status: {status}") from exc
        current = app.status if isinstance(app.status, AppStatus) else AppStatus(str(app.status))
        if new_status != current and new_status not in ALLOWED_TRANSITIONS.get(current, set()):
            raise ApiError(
                409, "INVALID_STATE", f"Cannot move from {current.value} to {new_status.value}."
            )
        if new_status != current:
            if new_status == AppStatus.killed and next_action_at:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    "Cannot schedule a followup on a killed application.",
                )
            payload: dict[str, Any] = {"from": current.value, "to": new_status.value}
            if note:
                payload["note"] = note
            db.add(ApplicationEvent(application_id=app.id, type="status_changed", payload=payload))
            app.status = new_status
            if new_status == AppStatus.submitted and app.applied_at is None:
                app.applied_at = datetime.now(timezone.utc)
            if new_status == AppStatus.killed:
                killed_at = datetime.now(timezone.utc)
                app.killed_at = killed_at
                app.next_action_at = None
                db.add(
                    ApplicationEvent(
                        application_id=app.id,
                        type="killed",
                        payload={
                            "from": current.value,
                            "killed_at": killed_at.isoformat(),
                            "killed_by": str(user.id),
                            "reason": note or None,
                        },
                    )
                )
    elif note:
        db.add(ApplicationEvent(application_id=app.id, type="note", payload={"note": note}))

    if notes is not None:
        app.notes = notes
    if next_action_at:
        try:
            parsed_dt = datetime.fromisoformat(next_action_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ApiError(422, "VALIDATION_ERROR", "next_action_at must be ISO-8601.") from exc
        app.next_action_at = parsed_dt

    await db.commit()
    await db.refresh(app)
    job = await _job_for(db, str(app.job_id))
    return _app_out(app, job)


async def kill_application(
    db: AsyncSession,
    user: User,
    application_id: str,
    *,
    reason: str | None = None,
) -> ApplicationOut:
    """Always-visible kill switch: stop followups and unattended apply.

    Idempotent — killing an already-killed application is a no-op and does
    not add a second audit event.
    """
    app = await db.get(Application, application_id)
    if app is None or str(app.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Application not found.")
    current = app.status if isinstance(app.status, AppStatus) else AppStatus(str(app.status))
    if current != AppStatus.killed:
        if AppStatus.killed not in ALLOWED_TRANSITIONS.get(current, set()):
            raise ApiError(409, "INVALID_STATE", f"Cannot move from {current.value} to killed.")
        killed_at = datetime.now(timezone.utc)
        db.add(
            ApplicationEvent(
                application_id=app.id,
                type="status_changed",
                payload={"from": current.value, "to": AppStatus.killed.value},
            )
        )
        app.status = AppStatus.killed
        app.killed_at = killed_at
        app.next_action_at = None
        db.add(
            ApplicationEvent(
                application_id=app.id,
                type="killed",
                payload={
                    "from": current.value,
                    "killed_at": killed_at.isoformat(),
                    "killed_by": str(user.id),
                    "reason": reason or None,
                },
            )
        )
        await db.commit()
        await db.refresh(app)
    job = await _job_for(db, str(app.job_id))
    return _app_out(app, job)


async def list_events(db: AsyncSession, user: User, application_id: str) -> list[ApplicationEvent]:
    app = await db.get(Application, application_id)
    if app is None or str(app.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Application not found.")
    rows = await db.scalars(
        select(ApplicationEvent)
        .where(ApplicationEvent.application_id == application_id)
        .order_by(ApplicationEvent.created_at.asc())
    )
    return list(rows.all())


async def schedule_followup(
    db: AsyncSession, user: User, application_id: str, next_action_at: str
) -> dict[str, Any]:
    app = await db.get(Application, application_id)
    if app is None or str(app.user_id) != str(user.id):
        raise ApiError(404, "NOT_FOUND", "Application not found.")
    current = app.status if isinstance(app.status, AppStatus) else AppStatus(str(app.status))
    if current == AppStatus.killed:
        raise ApiError(409, "APPLICATION_KILLED", "Application was killed; followups are disabled.")
    try:
        parsed_dt = datetime.fromisoformat(next_action_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError(422, "VALIDATION_ERROR", "next_action_at must be ISO-8601.") from exc
    app.next_action_at = parsed_dt

    # --- Hard cap & budget enforcement (F-ADM-03 / F-BATCH-05) ---
    settings = get_settings()
    app_limit = settings.monthly_application_limit
    budget_ceiling = settings.monthly_budget_usd

    # Count applications submitted this month for this user
    month_start = datetime.now(timezone.utc).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    app_count = await db.scalar(
        select(func.count(Application.id))
        .where(Application.user_id == user.id)
        .where(Application.status == AppStatus.submitted)
        .where(Application.applied_at >= month_start)
    )

    # Count cost this month (each application = one generation)
    cost_count = await db.scalar(
        select(func.count(Application.id))
        .where(Application.user_id == user.id)
        .where(Application.status == AppStatus.submitted)
        .where(Application.applied_at >= month_start)
    )

    app_count = int(app_count or 0)
    cost_count = int(cost_count or 0)

    exceed_limit = app_count + 1 > app_limit if app_limit > 0 else False
    # $1 per app until a paid generation/browser provider reports real cost.
    exceed_budget = (cost_count + 1) * 1.0 > budget_ceiling if budget_ceiling > 0 else False

    if exceed_limit:
        raise ApiError(
            422,
            "APPLICATION_LIMIT_EXCEEDED",
            f"Monthly application limit ({app_limit}) would be exceeded.",
        )
    if exceed_budget:
        raise ApiError(
            422, "BUDGET_EXCEEDED", f"Monthly budget (${budget_ceiling:.2f}) would be exceeded."
        )

    db.add(
        ApplicationEvent(
            application_id=app.id,
            type="followup_scheduled",
            payload={"next_action_at": parsed_dt.isoformat()},
        )
    )
    await db.commit()

    return {
        "application_id": str(app.id),
        "next_action_at": parsed_dt.isoformat(),
        "monthly_applications_submitted": app_count + 1,
        "monthly_budget_remaining": (
            round(budget_ceiling - (cost_count + 1) * 1.0, 2) if budget_ceiling > 0 else -1
        ),
    }
