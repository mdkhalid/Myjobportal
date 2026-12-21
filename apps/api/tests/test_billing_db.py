from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import BillingQuotaUsage, User, UserRole, UserStatus
from app.db.session import _async_dsn
from app.modules.billing.schemas import PlanCreate, SubscriptionCreate, WebhookEventCreate
from app.modules.billing.service import (
    assign_subscription,
    check_application_limit,
    create_plan,
    get_user_quota,
    handle_webhook,
    record_application,
    record_generation,
)


async def _user(db, prefix: str, *, admin: bool = False) -> User:
    user = User(
        email=f"{prefix}-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password("correct-horse-battery"),
        full_name="Billing DB Tester",
        role=UserRole.admin if admin else UserRole.user,
        status=UserStatus.active,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _scenarios() -> None:
    # Dedicated NullPool engine: the shared engine's pooled connections are
    # bound to the TestClient's event loop in a full-suite run.
    engine = create_async_engine(
        _async_dsn(get_settings().database_url), poolclass=NullPool
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        admin = await _user(db, "bill-db-admin", admin=True)
        user = await _user(db, "bill-db-user")

        # No subscription: settings-backed defaults apply.
        default = await get_user_quota(db, str(user.id))
        assert default.plan_id is None
        assert default.quota_monthly_applications == 300
        assert default.quota_monthly_budget_usd == 50.0

        plan = await create_plan(
            db,
            admin,
            PlanCreate(
                name=f"db-plan-{uuid.uuid4().hex[:8]}",
                quota_monthly_applications=2,
                quota_monthly_generations=3,
                quota_monthly_budget_usd=1.5,
            ),
        )
        await assign_subscription(
            db,
            admin,
            str(user.id),
            SubscriptionCreate(plan_id=plan.id, status="active"),
        )

        quota = await get_user_quota(db, str(user.id))
        assert quota.plan_id == plan.id
        assert quota.quota_monthly_applications == 2
        assert quota.applications_remaining == 2

        await record_application(db, str(user.id), cost_usd=0.5)
        await record_generation(db, str(user.id), cost_usd=0.25)
        quota = await get_user_quota(db, str(user.id))
        assert quota.monthly_applications_used == 1
        assert quota.monthly_generations_used == 1
        assert quota.monthly_budget_used == 0.75
        assert quota.applications_remaining == 1

        allowed = await check_application_limit(db, str(user.id))
        assert allowed.can_apply is True

        # Overspend is recorded (enforcement happens pre-submission) and reported.
        result = await record_application(db, str(user.id), cost_usd=2.0)
        assert result["budget_exceeded"] is True
        blocked = await check_application_limit(db, str(user.id))
        assert blocked.can_apply is False

        # A fresh calendar month starts with a new usage row.
        now = datetime.now(timezone.utc)
        previous_start = (now.replace(day=1) - timedelta(days=1)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        old = await db.scalar(
            select(BillingQuotaUsage).where(
                BillingQuotaUsage.user_id == str(user.id),
                BillingQuotaUsage.period_start != previous_start,
            )
        )
        assert old is not None
        old.period_start = previous_start
        await db.commit()
        fresh = await get_user_quota(db, str(user.id))
        assert fresh.monthly_applications_used == 0
        assert fresh.applications_remaining == 2

        # Unknown webhook events are acknowledged as ignored, not errors.
        event = await handle_webhook(
            db,
            WebhookEventCreate(
                event="invoice.unknown",
                data={},
                external_id=f"evt-{uuid.uuid4().hex[:8]}",
            ),
        )
        assert event.status == "ignored"
        assert event.error is not None

    await engine.dispose()


def test_billing_service_persistence() -> None:
    """One event loop and an isolated engine for all DB service calls."""
    asyncio.run(_scenarios())
