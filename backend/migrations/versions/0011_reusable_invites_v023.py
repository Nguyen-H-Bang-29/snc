"""SPEC v0.23: invite links are reusable; who joined is recorded on the user (users.invite_id)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-07 05:50:00

``invites.redeemed_by`` / ``redeemed_at`` (one user per invite) become ``users.invite_id`` (many
users per invite), backfilled from the old column. A redeemed invite is not reopened by this:
its 7-day expiry still applies, and after it the link is dead as before.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("invite_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_invite_id_invites"), "users", "invites", ["invite_id"], ["id"]
    )
    op.create_index(op.f("ix_users_invite_id"), "users", ["invite_id"])
    op.execute("UPDATE users u SET invite_id = i.id FROM invites i WHERE i.redeemed_by = u.id")
    op.drop_constraint(op.f("fk_invites_redeemed_by_users"), "invites", type_="foreignkey")
    op.drop_column("invites", "redeemed_at")
    op.drop_column("invites", "redeemed_by")


def downgrade() -> None:
    """Downgrade schema. Lossy: an invite can name one user again, so only the first to join
    through it is kept (the others stay members; only the link to their invite is lost)."""
    op.add_column("invites", sa.Column("redeemed_by", sa.UUID(), nullable=True))
    op.add_column("invites", sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        op.f("fk_invites_redeemed_by_users"), "invites", "users", ["redeemed_by"], ["id"]
    )
    op.execute(
        "UPDATE invites i SET redeemed_by = f.id, redeemed_at = f.created_at"
        " FROM (SELECT DISTINCT ON (invite_id) invite_id, id, created_at FROM users"
        "       WHERE invite_id IS NOT NULL ORDER BY invite_id, created_at, id) f"
        " WHERE f.invite_id = i.id"
    )
    op.drop_index(op.f("ix_users_invite_id"), table_name="users")
    op.drop_constraint(op.f("fk_users_invite_id_invites"), "users", type_="foreignkey")
    op.drop_column("users", "invite_id")
