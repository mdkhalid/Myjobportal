"""add notification preferences and email_sent_at (F-NOTIF-04/03)

Revision ID: phase2_013
Revises: phase2_012
Create Date: 2026-12-16

Per-user notification channel/quiet-hours preferences and the email_sent_at
marker used by digest delivery. RLS is enabled (not FORCEd) and scoped to the
owner via app.user_id, consistent with phase2_010+.
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op
from app.db.models import Base, NotificationPreference

revision: str = "phase2_013"
down_revision: Union[str, None] = "phase2_012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SETTING = "nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.add_column(
        "notifications",
        sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True),
    )

    Base.metadata.create_all(bind=op.get_bind(), tables=[NotificationPreference.__table__])

    op.execute("ALTER TABLE notification_preferences ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY notification_preferences_user_isolation ON notification_preferences "
        f"USING (user_id = {_SETTING}) WITH CHECK (user_id = {_SETTING})"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON notification_preferences TO myjobportal_app"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON notification_preferences FROM myjobportal_app"
    )
    op.execute(
        "DROP POLICY IF EXISTS notification_preferences_user_isolation ON notification_preferences"
    )
    op.execute("ALTER TABLE notification_preferences DISABLE ROW LEVEL SECURITY")
    op.drop_table("notification_preferences")
    op.drop_column("notifications", "email_sent_at")
