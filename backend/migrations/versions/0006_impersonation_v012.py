"""SPEC v0.12: impersonation within the manage rule (A10)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-06 03:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "impersonations",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("target_id", sa.UUID(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("actor_id <> target_id", name=op.f("ck_impersonations_not_self")),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_impersonations_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["target_id"], ["users.id"], name=op.f("fk_impersonations_target_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_impersonations")),
    )
    op.create_index(
        op.f("ix_impersonations_target_id_started_at"),
        "impersonations",
        ["target_id", "started_at"],
    )
    op.add_column("sessions", sa.Column("impersonation_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_sessions_impersonation_id_impersonations"),
        "sessions",
        "impersonations",
        ["impersonation_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(op.f("ix_sessions_impersonation_id"), "sessions", ["impersonation_id"])


def downgrade() -> None:
    """Downgrade schema. Lossy: impersonation sessions and the audit trail are dropped."""
    op.execute("DELETE FROM sessions WHERE impersonation_id IS NOT NULL")
    op.drop_index(op.f("ix_sessions_impersonation_id"), table_name="sessions")
    op.drop_constraint(
        op.f("fk_sessions_impersonation_id_impersonations"), "sessions", type_="foreignkey"
    )
    op.drop_column("sessions", "impersonation_id")
    op.drop_index(op.f("ix_impersonations_target_id_started_at"), table_name="impersonations")
    op.drop_table("impersonations")
