"""initial schema (SPEC §5)

Revision ID: 0001
Revises:
Create Date: 2026-12-05 16:26:54.784697

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.types import UserDefinedType

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class _Ltree(UserDefinedType[str]):
    """Frozen copy of snc.models.Ltree: migrations must not import evolving app code."""

    cache_ok = True

    def get_col_spec(self, **_kw: object) -> str:
        return "LTREE"


# SPEC §4 History: bill_log is append-only. Enforced in the DB, not just by convention.
_APPEND_ONLY_FN = """
CREATE FUNCTION bill_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'bill_log is append-only (% rejected)', TG_OP
    USING ERRCODE = 'restrict_violation';
END $$;
"""
_APPEND_ONLY_TRG = """
CREATE TRIGGER bill_log_append_only
  BEFORE UPDATE OR DELETE OR TRUNCATE ON bill_log
  FOR EACH STATEMENT EXECUTE FUNCTION bill_log_append_only();
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS ltree")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.create_table(
        "email_otps",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("code_hash", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_otps")),
    )
    op.create_index(
        op.f("ix_email_otps_email_created_at"), "email_otps", ["email", "created_at"], unique=False
    )
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("google_sub", sa.Text(), nullable=True),
        sa.Column("inviter_id", sa.UUID(), nullable=True),
        sa.Column("path", _Ltree(), nullable=False),
        sa.Column("can_invite", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bank_bin", sa.Text(), nullable=True),
        sa.Column("bank_account_no", sa.Text(), nullable=True),
        sa.Column("bank_account_name", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(bank_bin IS NULL) = (bank_account_no IS NULL)"
            " AND (bank_bin IS NULL) = (bank_account_name IS NULL)",
            name=op.f("ck_users_bank_all_or_none"),
        ),
        sa.ForeignKeyConstraint(
            ["inviter_id"], ["users.id"], name=op.f("fk_users_inviter_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.UniqueConstraint("google_sub", name=op.f("uq_users_google_sub")),
        sa.UniqueConstraint("path", name=op.f("uq_users_path")),
    )
    op.create_index("ix_users_path_gist", "users", ["path"], unique=False, postgresql_using="gist")
    op.create_table(
        "events",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("host_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("activity", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("location", sa.Text(), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=True),
        sa.Column("rsvp_cutoff", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), server_default="", nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "capacity IS NULL OR capacity >= 1", name=op.f("ck_events_capacity_positive")
        ),
        sa.CheckConstraint(
            "ends_at IS NULL OR ends_at > starts_at", name=op.f("ck_events_ends_after_starts")
        ),
        sa.CheckConstraint(
            "rsvp_cutoff IS NULL OR rsvp_cutoff <= starts_at",
            name=op.f("ck_events_cutoff_le_starts"),
        ),
        sa.ForeignKeyConstraint(["host_id"], ["users.id"], name=op.f("fk_events_host_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
    )
    op.create_index(op.f("ix_events_starts_at"), "events", ["starts_at"], unique=False)
    op.create_table(
        "invites",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("inviter_id", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("redeemed_by", sa.UUID(), nullable=True),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["inviter_id"], ["users.id"], name=op.f("fk_invites_inviter_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["redeemed_by"], ["users.id"], name=op.f("fk_invites_redeemed_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invites")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_invites_token_hash")),
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sessions_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_sessions")),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"], unique=False)
    op.create_table(
        "bills",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("no", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=True),
        sa.Column("creditor_id", sa.UUID(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("total_vnd", sa.BigInteger(), nullable=False),
        sa.Column("split", sa.Text(), nullable=False),
        sa.Column("creditor_residue_vnd", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("split IN ('equal', 'exact')", name=op.f("ck_bills_split_enum")),
        sa.CheckConstraint("creditor_residue_vnd >= 0", name=op.f("ck_bills_residue_nonneg")),
        sa.CheckConstraint("total_vnd > 0", name=op.f("ck_bills_total_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_bills_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["creditor_id"], ["users.id"], name=op.f("fk_bills_creditor_id_users")
        ),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], name=op.f("fk_bills_event_id_events")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bills")),
        sa.UniqueConstraint("no", name=op.f("uq_bills_no")),
    )
    op.create_index(op.f("ix_bills_event_id"), "bills", ["event_id"], unique=False)
    op.create_table(
        "rsvps",
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("guests", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "joined_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("late_leave", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'left') = (left_at IS NOT NULL)", name=op.f("ck_rsvps_left_at_iff_left")
        ),
        sa.CheckConstraint(
            "status IN ('going', 'waitlist', 'left')", name=op.f("ck_rsvps_status_enum")
        ),
        sa.CheckConstraint("guests >= 0", name=op.f("ck_rsvps_guests_nonneg")),
        sa.ForeignKeyConstraint(
            ["event_id"], ["events.id"], name=op.f("fk_rsvps_event_id_events"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_rsvps_user_id_users")),
        sa.PrimaryKeyConstraint("event_id", "user_id", name=op.f("pk_rsvps")),
    )
    op.create_table(
        "bill_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("bill_id", sa.UUID(), nullable=False),
        sa.Column("actor_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("debtor_id", sa.UUID(), nullable=True),
        sa.Column(
            "payload", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('created', 'edited', 'voided', 'share_paid', 'share_unpaid')",
            name=op.f("ck_bill_log_kind_enum"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_bill_log_actor_id_users")
        ),
        sa.ForeignKeyConstraint(["bill_id"], ["bills.id"], name=op.f("fk_bill_log_bill_id_bills")),
        sa.ForeignKeyConstraint(
            ["debtor_id"], ["users.id"], name=op.f("fk_bill_log_debtor_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bill_log")),
    )
    op.create_index(op.f("ix_bill_log_bill_id_id"), "bill_log", ["bill_id", "id"], unique=False)
    op.create_table(
        "bill_shares",
        sa.Column("bill_id", sa.UUID(), nullable=False),
        sa.Column("debtor_id", sa.UUID(), nullable=False),
        sa.Column("units", sa.Integer(), nullable=False),
        sa.Column("amount_vnd", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), server_default="unpaid", nullable=False),
        sa.Column("status_set_by", sa.UUID(), nullable=True),
        sa.Column("status_set_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('unpaid', 'paid')", name=op.f("ck_bill_shares_status_enum")),
        sa.CheckConstraint("amount_vnd >= 0", name=op.f("ck_bill_shares_amount_nonneg")),
        sa.CheckConstraint("units >= 1", name=op.f("ck_bill_shares_units_positive")),
        sa.ForeignKeyConstraint(
            ["bill_id"], ["bills.id"], name=op.f("fk_bill_shares_bill_id_bills"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["debtor_id"], ["users.id"], name=op.f("fk_bill_shares_debtor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["status_set_by"], ["users.id"], name=op.f("fk_bill_shares_status_set_by_users")
        ),
        sa.PrimaryKeyConstraint("bill_id", "debtor_id", name=op.f("pk_bill_shares")),
    )
    op.create_index(op.f("ix_bill_shares_debtor_id"), "bill_shares", ["debtor_id"], unique=False)
    op.execute(_APPEND_ONLY_FN)
    op.execute(_APPEND_ONLY_TRG)


def downgrade() -> None:
    """Downgrade schema. Extensions are left installed (they may be shared)."""
    op.execute("DROP TRIGGER bill_log_append_only ON bill_log")
    op.execute("DROP FUNCTION bill_log_append_only()")
    op.drop_index(op.f("ix_bill_shares_debtor_id"), table_name="bill_shares")
    op.drop_table("bill_shares")
    op.drop_index(op.f("ix_bill_log_bill_id_id"), table_name="bill_log")
    op.drop_table("bill_log")
    op.drop_table("rsvps")
    op.drop_index(op.f("ix_bills_event_id"), table_name="bills")
    op.drop_table("bills")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_table("invites")
    op.drop_index(op.f("ix_events_starts_at"), table_name="events")
    op.drop_table("events")
    op.drop_index("ix_users_path_gist", table_name="users", postgresql_using="gist")
    op.drop_table("users")
    op.drop_index(op.f("ix_email_otps_email_created_at"), table_name="email_otps")
    op.drop_table("email_otps")
