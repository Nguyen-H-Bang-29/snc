"""SPEC v0.22: optional event end time (events.ends_at)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-07 05:40:00

No backfill: every existing event stays open-ended (null).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("events", sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_events_ends_at_within_a_day"),
        "events",
        "ends_at IS NULL OR (ends_at > starts_at AND ends_at <= starts_at + interval '24 hours')",
    )


def downgrade() -> None:
    """Downgrade schema. Lossy: end times are dropped."""
    op.drop_constraint(op.f("ck_events_ends_at_within_a_day"), "events", type_="check")
    op.drop_column("events", "ends_at")
