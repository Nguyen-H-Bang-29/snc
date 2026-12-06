"""SPEC v0.4 tree: parent_id vs invited_by, invite placement

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05 22:40:00

``users.inviter_id`` meant both "tree parent" and "who invited". v0.4 peer invites split them:
the column becomes ``parent_id`` (paths are unchanged, so every existing row keeps its place)
and ``invited_by`` is back-filled from it, since before v0.4 every invite was a child invite.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("users", "inviter_id", new_column_name="parent_id")
    op.execute(
        "ALTER TABLE users RENAME CONSTRAINT fk_users_inviter_id_users TO fk_users_parent_id_users"
    )
    op.add_column("users", sa.Column("invited_by", sa.UUID(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_invited_by_users"), "users", "users", ["invited_by"], ["id"]
    )
    op.execute("UPDATE users SET invited_by = parent_id")
    op.create_check_constraint(
        op.f("ck_users_parent_iff_inviter"), "users", "(parent_id IS NULL) = (invited_by IS NULL)"
    )
    op.add_column(
        "invites", sa.Column("placement", sa.Text(), server_default="child", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_invites_placement_enum"), "invites", "placement IN ('child', 'peer')"
    )


def downgrade() -> None:
    """Downgrade schema. Lossy: who invited a peer is dropped (parent_id is kept as inviter_id)."""
    op.drop_constraint(op.f("ck_invites_placement_enum"), "invites", type_="check")
    op.drop_column("invites", "placement")
    op.drop_constraint(op.f("ck_users_parent_iff_inviter"), "users", type_="check")
    op.drop_constraint(op.f("fk_users_invited_by_users"), "users", type_="foreignkey")
    op.drop_column("users", "invited_by")
    op.execute(
        "ALTER TABLE users RENAME CONSTRAINT fk_users_parent_id_users TO fk_users_inviter_id_users"
    )
    op.alter_column("users", "parent_id", new_column_name="inviter_id")
