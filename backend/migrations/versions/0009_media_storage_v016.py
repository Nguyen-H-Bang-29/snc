"""SPEC v0.16: static QR images move to object storage; the row keeps only the object key.

``pay_qr`` (bytea) and ``pay_qr_type`` are dropped. No database holds image bytes yet (uploads
were 501 until this iteration), and a migration must not do network I/O, so upgrade refuses to
run instead of losing an image: move them by hand first if this ever fires.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    held = op.get_bind().execute(sa.text("SELECT count(*) FROM users WHERE pay_qr IS NOT NULL"))
    if held.scalar_one():
        raise RuntimeError("users.pay_qr holds images; copy them to the media bucket first")
    op.drop_constraint(op.f("ck_users_pay_qr_type_enum"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_pay_qr_all_or_none"), "users", type_="check")
    op.drop_column("users", "pay_qr_type")
    op.drop_column("users", "pay_qr")
    op.add_column("users", sa.Column("pay_qr_key", sa.Text(), nullable=True))
    op.create_unique_constraint(op.f("uq_users_pay_qr_key"), "users", ["pay_qr_key"])
    op.create_check_constraint(
        op.f("ck_users_pay_qr_key_format"),
        "users",
        r"pay_qr_key ~ '^pay-qr/[0-9a-f]{32}\.(png|jpg)$'",
    )


def downgrade() -> None:
    held = op.get_bind().execute(sa.text("SELECT count(*) FROM users WHERE pay_qr_key IS NOT NULL"))
    if held.scalar_one():
        raise RuntimeError("users reference media objects; downgrading would orphan them")
    op.drop_constraint(op.f("ck_users_pay_qr_key_format"), "users", type_="check")
    op.drop_constraint(op.f("uq_users_pay_qr_key"), "users", type_="unique")
    op.drop_column("users", "pay_qr_key")
    op.add_column("users", sa.Column("pay_qr", sa.LargeBinary(), nullable=True))
    op.add_column("users", sa.Column("pay_qr_type", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_users_pay_qr_all_or_none"), "users", "(pay_qr IS NULL) = (pay_qr_type IS NULL)"
    )
    op.create_check_constraint(
        op.f("ck_users_pay_qr_type_enum"), "users", "pay_qr_type IN ('image/png', 'image/jpeg')"
    )
