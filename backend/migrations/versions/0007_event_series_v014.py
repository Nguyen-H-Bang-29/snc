"""SPEC v0.14: weekly copies form a series (events.series_id)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06 07:00:00

Existing copies stay unlinked (SPEC §4 Series): they cannot be told apart from look-alike
one-off events reliably.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("events", sa.Column("series_id", sa.UUID(), nullable=True))
    op.create_index(op.f("ix_events_series_id_starts_at"), "events", ["series_id", "starts_at"])


def downgrade() -> None:
    """Downgrade schema. Lossy: series links are dropped."""
    op.drop_index(op.f("ix_events_series_id_starts_at"), table_name="events")
    op.drop_column("events", "series_id")
