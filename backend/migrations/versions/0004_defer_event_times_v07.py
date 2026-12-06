"""SPEC v0.7: defer event end time, RSVP cutoff and late-leave

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05 23:30:00

v0.7 removes ``events.ends_at``, ``events.rsvp_cutoff`` and ``rsvps.late_leave`` for this
iteration (SPEC §8: deferred, may return). Dropping a column drops the CHECKs on it, but they are
dropped by name first so the downgrade mirrors the upgrade exactly.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f("ck_events_ends_after_starts"), "events", type_="check")
    op.drop_constraint(op.f("ck_events_cutoff_le_starts"), "events", type_="check")
    op.drop_column("events", "ends_at")
    op.drop_column("events", "rsvp_cutoff")
    op.drop_column("rsvps", "late_leave")


def downgrade() -> None:
    """Downgrade schema. Lossy: the columns come back empty (NULL / false)."""
    op.add_column(
        "rsvps",
        sa.Column("late_leave", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column("events", sa.Column("rsvp_cutoff", sa.DateTime(timezone=True), nullable=True))
    op.add_column("events", sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_events_cutoff_le_starts"),
        "events",
        "rsvp_cutoff IS NULL OR rsvp_cutoff <= starts_at",
    )
    op.create_check_constraint(
        op.f("ck_events_ends_after_starts"), "events", "ends_at IS NULL OR ends_at > starts_at"
    )
