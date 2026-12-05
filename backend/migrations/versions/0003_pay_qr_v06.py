"""SPEC v0.5/v0.6: static pay-QR image; bill creator = creditor

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05 23:10:00

v0.5 adds ``users.pay_qr`` (+ media type) as a fallback to VietQR. v0.6 makes the bill creator
always the creditor, so ``bills.created_by`` is redundant and dropped. A pre-v0.6 bill whose
creator differed from its creditor loses that fact; no such rows exist (bills are unimplemented).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("pay_qr", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("pay_qr_type", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_users_pay_qr_all_or_none"), "users", "(pay_qr IS NULL) = (pay_qr_type IS NULL)"
    )
    op.create_check_constraint(
        op.f("ck_users_pay_qr_type_enum"), "users", "pay_qr_type IN ('image/png', 'image/jpeg')"
    )
    op.drop_constraint(op.f("fk_bills_created_by_users"), "bills", type_="foreignkey")
    op.drop_column("bills", "created_by")


def downgrade() -> None:
    """Downgrade schema. Lossy: uploaded QR images are dropped; created_by := creditor_id."""
    op.add_column("bills", sa.Column("created_by", sa.UUID(), nullable=True))
    op.execute("UPDATE bills SET created_by = creditor_id")
    op.alter_column("bills", "created_by", nullable=False)
    op.create_foreign_key(
        op.f("fk_bills_created_by_users"), "bills", "users", ["created_by"], ["id"]
    )
    op.drop_constraint(op.f("ck_users_pay_qr_type_enum"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_pay_qr_all_or_none"), "users", type_="check")
    op.drop_column("users", "pay_qr_type")
    op.drop_column("users", "pay_qr")
