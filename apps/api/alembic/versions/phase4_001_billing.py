"""add billing tables with RLS (Phase 4: plans, quotas, invoices, webhooks)

Revision ID: phase4_001
Revises: phase2_021
Create Date: 2026-12-21

Plans are deployment-global catalog rows readable by any app session (admin
writes are authorized by ``require_admin`` in the API layer). Subscriptions,
monthly usage and invoices are user-owned and ship with user-isolation RLS.
Webhook events are an append-only delivery log: the endpoint validates a
shared secret before writing, so INSERT is open to any app session; no
UPDATE/DELETE grant is given.
"""

from typing import Sequence, Union

from alembic import op
from app.db.models import (
    Base,
    BillingInvoice,
    BillingPlan,
    BillingQuotaUsage,
    BillingSubscription,
    BillingWebhookEvent,
)

revision: str = "phase4_001"
down_revision: Union[str, None] = "phase2_021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SETTING = "nullif(current_setting('app.user_id', true), '')::uuid"


def _user_table(name: str) -> None:
    op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {name}_user_isolation ON {name} "
        f"USING (user_id = {_SETTING}) WITH CHECK (user_id = {_SETTING})"
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {name} TO myjobportal_app")


def upgrade() -> None:
    Base.metadata.create_all(
        bind=op.get_bind(),
        tables=[
            BillingPlan.__table__,
            BillingSubscription.__table__,
            BillingQuotaUsage.__table__,
            BillingInvoice.__table__,
            BillingWebhookEvent.__table__,
        ],
    )

    # Plan catalog: readable by all app sessions, writes need a scoped user.
    op.execute("ALTER TABLE billing_plans ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY billing_plans_read_access ON billing_plans FOR SELECT USING (true)")
    for action, clause in (
        ("INSERT", f"WITH CHECK ({_SETTING} IS NOT NULL)"),
        ("UPDATE", f"USING ({_SETTING} IS NOT NULL) WITH CHECK ({_SETTING} IS NOT NULL)"),
        ("DELETE", f"USING ({_SETTING} IS NOT NULL)"),
    ):
        op.execute(
            f"CREATE POLICY billing_plans_{action.lower()}_access ON billing_plans "
            f"FOR {action} {clause}"
        )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON billing_plans TO myjobportal_app")

    for table in (
        "billing_subscriptions",
        "billing_quota_usage",
        "billing_invoices",
    ):
        _user_table(table)

    # Webhook log: secret-validated at the API boundary; append-only in DB.
    op.execute("ALTER TABLE billing_webhook_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY billing_webhook_events_read_access ON billing_webhook_events "
        "FOR SELECT USING (true)"
    )
    op.execute(
        "CREATE POLICY billing_webhook_events_insert_access ON billing_webhook_events "
        "FOR INSERT WITH CHECK (true)"
    )
    op.execute("GRANT SELECT, INSERT ON billing_webhook_events TO myjobportal_app")


def downgrade() -> None:
    for table in (
        "billing_webhook_events",
        "billing_invoices",
        "billing_quota_usage",
        "billing_subscriptions",
        "billing_plans",
    ):
        op.execute(f"REVOKE ALL ON {table} FROM myjobportal_app")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"DROP TABLE IF EXISTS {table}")
