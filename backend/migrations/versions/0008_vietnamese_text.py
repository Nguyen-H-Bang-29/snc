"""Vietnamese text: ICU collation for names, NFC for stored text

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06 07:20:00

- ``vi_vn`` collation (ICU, locale vi-VN): alphabetical order a ă â b c d đ e ê … The database
  default (often en_US.utf8) sorts "Đức" after every Latin letter.
- From now on the API stores NFC (schemas.common.nfc_deep); rows written before are normalised
  here. bill_log is append-only (trigger) and keeps its snapshots as they were.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TEXT_COLUMNS = {
    "users": ["display_name", "bank_account_name"],
    "events": ["title", "activity", "location", "notes"],
    "bills": ["title"],
}


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE COLLATION IF NOT EXISTS vi_vn (provider = icu, locale = 'vi-VN')")
    for table, columns in _TEXT_COLUMNS.items():
        sets = ", ".join(f"{c} = normalize({c}, NFC)" for c in columns)
        drifted = " OR ".join(f"{c} IS NOT NFC NORMALIZED" for c in columns)
        op.execute(f"UPDATE {table} SET {sets} WHERE {drifted}")  # noqa: S608  # constant names


def downgrade() -> None:
    """Downgrade schema. Normalised text stays NFC (equivalent text, nothing to restore)."""
    op.execute("DROP COLLATION IF EXISTS vi_vn")
