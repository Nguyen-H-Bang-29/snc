"""SPEC v0.9: password login, email verification state, manager-issued reset links

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06 00:20:00

Before v0.9 an account could only be created and used through email OTP or Google
(``email_verified = true``), so every existing row is back-filled as verified at its creation.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("password_set_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("UPDATE users SET email_verified_at = created_at")
    op.create_check_constraint(
        op.f("ck_users_password_set_together"),
        "users",
        "(password_hash IS NULL) = (password_set_at IS NULL)",
    )
    op.create_table(
        "password_resets",
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_password_resets_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_password_resets_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_password_resets")),
    )
    op.create_index(
        "ix_password_resets_one_live_per_user",
        "password_resets",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema. Lossy: passwords and reset links are dropped."""
    op.drop_index("ix_password_resets_one_live_per_user", table_name="password_resets")
    op.drop_table("password_resets")
    op.drop_constraint(op.f("ck_users_password_set_together"), "users", type_="check")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "password_set_at")
    op.drop_column("users", "password_hash")
