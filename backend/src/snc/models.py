"""ORM mapping of SPEC §5. The Alembic migration is the DDL source of truth;
tests/test_migrations.py asserts this metadata and the migrated schema agree.

Enumerations are ``text`` + ``CHECK`` rather than Postgres ENUM types: adding a value to a PG
enum cannot run inside a transaction on older servers and cannot be removed at all, whereas a
CHECK constraint is a one-line migration. Cost: no catalog-level type, a few bytes per row.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Final, Literal, override

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    PrimaryKeyConstraint,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB, UUID
from sqlalchemy.dialects.postgresql.base import ischema_names
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

RsvpStatus = Literal["going", "waitlist", "left"]
SplitMode = Literal["equal", "exact"]
ShareStatus = Literal["unpaid", "paid"]
BillLogKind = Literal["created", "edited", "voided", "share_paid", "share_unpaid"]
InvitePlacement = Literal["child", "peer"]

# Vietnamese alphabetical order (a ă â b c d đ e ê …) for names; created by migration 0008 from ICU,
# so a server without ICU fails at migrate time, not on the first query.
VI_COLLATION: Final = "vi_vn"


class Ltree(UserDefinedType[str]):
    """Postgres ``ltree`` (contrib); Python side is the dotted label path, e.g. ``"u1.u7"``."""

    cache_ok = True

    @override
    def get_col_spec(self, **_kw: Any) -> str:  # Any: mirrors SQLAlchemy's signature
        return "LTREE"


# Teach the PG dialect's reflection about ltree so Alembic autogenerate/compare sees the
# column type instead of warning and skipping it.
# pyright infers ischema_names from its literal (JSON types); it is really dict[str, type].
ischema_names["ltree"] = Ltree  # pyright: ignore[reportArgumentType]


NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _ts_null() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True))


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )


def _user_fk(*, nullable: bool = False) -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=nullable)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_path_gist", "path", postgresql_using="gist"),
        CheckConstraint(
            "(bank_bin IS NULL) = (bank_account_no IS NULL)"
            " AND (bank_bin IS NULL) = (bank_account_name IS NULL)",
            name="bank_all_or_none",
        ),
        # Root is the only node without a parent, and the only one nobody invited.
        CheckConstraint("(parent_id IS NULL) = (invited_by IS NULL)", name="parent_iff_inviter"),
        CheckConstraint(
            r"pay_qr_key ~ '^pay-qr/[0-9a-f]{32}\.(png|jpg)$'", name="pay_qr_key_format"
        ),
        CheckConstraint(
            "(password_hash IS NULL) = (password_set_at IS NULL)", name="password_set_together"
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    display_name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(CITEXT(), unique=True)
    google_sub: Mapped[str | None] = mapped_column(Text, unique=True)
    # Tree parent (path minus last label); differs from invited_by for peer invites (SPEC §4).
    parent_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    invited_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    # The invite this user joined through (SPEC v0.23 §4 Invites); null for roots and for users
    # created before invites recorded it. use_alter: users and invites reference each other.
    invite_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invites.id", use_alter=True), index=True
    )
    path: Mapped[str] = mapped_column(Ltree(), unique=True)
    can_invite: Mapped[bool] = mapped_column(Boolean, server_default="true")
    revoked_at: Mapped[datetime | None] = _ts_null()
    bank_bin: Mapped[str | None] = mapped_column(Text)
    bank_account_no: Mapped[str | None] = mapped_column(Text)
    bank_account_name: Mapped[str | None] = mapped_column(Text)
    # Static QR (SPEC v0.16 §4 Media storage): object key in the media bucket, not the image.
    pay_qr_key: Mapped[str | None] = mapped_column(Text, unique=True)
    # Argon2id PHC string (SPEC §4 Password); parameters live in the string itself.
    password_hash: Mapped[str | None] = mapped_column(Text)
    password_set_at: Mapped[datetime | None] = _ts_null()
    # Null after password signup until the first OTP or Google login with this email.
    email_verified_at: Mapped[datetime | None] = _ts_null()
    created_at: Mapped[datetime] = _now()


class Invite(Base):
    __tablename__ = "invites"
    __table_args__ = (CheckConstraint("placement IN ('child', 'peer')", name="placement_enum"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    inviter_id: Mapped[uuid.UUID] = _user_fk()
    placement: Mapped[InvitePlacement] = mapped_column(Text, server_default="child")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = _ts_null()
    created_at: Mapped[datetime] = _now()


class PasswordReset(Base):
    """Manager-issued one-time reset link (SPEC §4 Reset links). At most one unused per user."""

    __tablename__ = "password_resets"
    __table_args__ = (
        Index(
            "ix_password_resets_one_live_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("consumed_at IS NULL"),
        ),
    )

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    created_by: Mapped[uuid.UUID] = _user_fk()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = _ts_null()
    created_at: Mapped[datetime] = _now()


class Impersonation(Base):
    """SPEC §4 Impersonation: the audit trail of a manager acting as a member (A10)."""

    __tablename__ = "impersonations"
    __table_args__ = (
        CheckConstraint("actor_id <> target_id", name="not_self"),
        Index(None, "target_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    actor_id: Mapped[uuid.UUID] = _user_fk()
    target_id: Mapped[uuid.UUID] = _user_fk()
    started_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = _ts_null()


class Session(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = _now()
    # Set on the target's session while a manager impersonates them (never slides).
    impersonation_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("impersonations.id", ondelete="CASCADE"), index=True
    )


class EmailOtp(Base):
    __tablename__ = "email_otps"
    __table_args__ = (Index(None, "email", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(CITEXT())
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    consumed_at: Mapped[datetime | None] = _ts_null()
    created_at: Mapped[datetime] = _now()


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("capacity IS NULL OR capacity >= 1", name="capacity_positive"),
        # SPEC v0.22 §4 End time; mirrored by events.check_end (which answers 422 first).
        CheckConstraint(
            "ends_at IS NULL"
            " OR (ends_at > starts_at AND ends_at <= starts_at + interval '24 hours')",
            name="ends_at_within_a_day",
        ),
        Index(None, "starts_at"),
        Index(None, "series_id", "starts_at"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    host_id: Mapped[uuid.UUID] = _user_fk()
    title: Mapped[str] = mapped_column(Text)
    activity: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Null = open-ended (SPEC v0.22 §4 End time).
    ends_at: Mapped[datetime | None] = _ts_null()
    location: Mapped[str] = mapped_column(Text)
    capacity: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str] = mapped_column(Text, server_default="")
    # SPEC §4 Series: weekly copies share it; null for a one-off.
    series_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    cancelled_at: Mapped[datetime | None] = _ts_null()
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class Rsvp(Base):
    __tablename__ = "rsvps"
    __table_args__ = (
        PrimaryKeyConstraint("event_id", "user_id"),
        CheckConstraint("guests >= 0", name="guests_nonneg"),
        CheckConstraint("status IN ('going', 'waitlist', 'left')", name="status_enum"),
        CheckConstraint("(status = 'left') = (left_at IS NOT NULL)", name="left_at_iff_left"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = _user_fk()
    guests: Mapped[int] = mapped_column(Integer, server_default="0")
    status: Mapped[str] = mapped_column(Text)
    joined_at: Mapped[datetime] = _now()
    left_at: Mapped[datetime | None] = _ts_null()


class Bill(Base):
    __tablename__ = "bills"
    __table_args__ = (
        CheckConstraint("total_vnd > 0", name="total_positive"),
        CheckConstraint("creditor_residue_vnd >= 0", name="residue_nonneg"),
        CheckConstraint("split IN ('equal', 'exact')", name="split_enum"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    no: Mapped[int] = mapped_column(Integer, Identity(), unique=True)
    title: Mapped[str] = mapped_column(Text)
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id"), index=True
    )
    # Always the creator (SPEC v0.6); there is no separate created_by.
    creditor_id: Mapped[uuid.UUID] = _user_fk()
    total_vnd: Mapped[int] = mapped_column(BigInteger)
    split: Mapped[str] = mapped_column(Text)
    creditor_residue_vnd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    voided_at: Mapped[datetime | None] = _ts_null()
    created_at: Mapped[datetime] = _now()


class BillShare(Base):
    __tablename__ = "bill_shares"
    __table_args__ = (
        PrimaryKeyConstraint("bill_id", "debtor_id"),
        CheckConstraint("units >= 1", name="units_positive"),
        CheckConstraint("amount_vnd >= 0", name="amount_nonneg"),
        CheckConstraint("status IN ('unpaid', 'paid')", name="status_enum"),
        Index(None, "debtor_id"),
    )

    bill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bills.id", ondelete="CASCADE")
    )
    debtor_id: Mapped[uuid.UUID] = _user_fk()
    units: Mapped[int] = mapped_column(Integer)
    amount_vnd: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(Text, server_default="unpaid")
    status_set_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    status_set_at: Mapped[datetime | None] = _ts_null()


class BillLog(Base):
    """Append-only (SPEC §4 *History*); the migration installs a trigger rejecting UPDATE/DELETE."""

    __tablename__ = "bill_log"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('created', 'edited', 'voided', 'share_paid', 'share_unpaid')",
            name="kind_enum",
        ),
        Index(None, "bill_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    bill_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("bills.id"))
    actor_id: Mapped[uuid.UUID] = _user_fk()
    kind: Mapped[str] = mapped_column(Text)
    debtor_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    # Any: arbitrary JSON document (BillDraft snapshots, void reason); validated at the API edge.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    at: Mapped[datetime] = _now()
