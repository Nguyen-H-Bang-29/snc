"""Operator commands that touch the database (SPEC v0.18 §4 Groups)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from snc import admin
from tests.factories import make_user

# db.get(Event, …) / db.get(Bill, …), or select(Event).where(Event.id == …) (same for Bill).
_BY_ID = re.compile(r"db\.get\((Event|Bill),|select\((Event|Bill)\)\.where\(\2\.id==")
SRC = Path(__file__).resolve().parents[1] / "src" / "snc"


@pytest.mark.db
async def test_each_root_starts_a_group_and_an_email_has_only_one(db: AsyncSession) -> None:
    first = await make_user(db, "ua")
    await make_user(db, "ua1", first)

    second = await admin.add_root(db, "chu-moi@example.com", "Chủ mới")
    again = await admin.add_root(db, "ua1@example.com", "Trùng")

    assert second is not None
    assert again is None
    listed = {root: members for root, _, _, members in await admin.groups(db)}
    assert listed[first.id] == 2
    assert listed[second] == 1


def test_events_and_bills_are_loaded_by_id_only_through_isolation() -> None:
    """Every id lookup goes through snc.isolation, so the group rule lives in one place. A load
    by id elsewhere (``select(Event).where(Event.id == …)``, ``db.get(Bill, …)``) fails here."""
    # A bill's own event is derived from an already-scoped bill, not from caller input.
    allowed = {("bill_views.py", "db.get(Event, bill.event_id)")}
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        if path.name == "isolation.py":
            continue
        text = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.Call):
                continue
            call = ast.get_source_segment(text, node) or ""
            flat = re.sub(r"\s+", "", call)
            if _BY_ID.match(flat) and (path.name, call) not in allowed:
                offenders.append(f"{path.relative_to(SRC)}: {call.splitlines()[0]}")
    assert offenders == []
    # The pattern itself catches what it should (so an empty list means something).
    assert _BY_ID.match("select(Event).where(Event.id==event_id)")
    assert _BY_ID.match("db.get(Bill,bill_id)")
    assert not _BY_ID.match("db.get(BillShare,(bill.id,debtor_id))")
