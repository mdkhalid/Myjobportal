"""archive-first lifecycle marker for matches (F-PHASE3-01)

Revision ID: phase2_018
Revises: phase2_017

The original partition DDL attempted to turn the existing ``matches`` table
into a declarative partitioned table using row-level triggers and schema-
qualified function names that do not exist. That approach is not safe here:
``saved_search_alerts.match_id`` references ``matches.id`` alone, while a
partitioned table requires referenced unique keys to include the partition
key. Row-level ``BEFORE INSERT`` triggers are also rejected on partitioned
parents.

This revision is therefore retained as a chain marker. The lifecycle work is
implemented by the archive schema in ``phase2_021`` and the retention CLI;
declarative partitioning remains a follow-up that requires an FK redesign.
"""

from typing import Sequence, Union

revision: str = "phase2_018"
down_revision: Union[str, None] = "phase2_017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No schema changes: superseded by the archive-first lifecycle."""
    return None


def downgrade() -> None:
    """No schema changes to reverse."""
    return None
