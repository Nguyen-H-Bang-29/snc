"""Group isolation (SPEC v0.18 §4 Groups): the only module that knows one deployment can hold
several invite trees. Nothing else mentions groups.

A group is one root's tree: the users whose ltree ``path`` starts with that root's label. Events
belong to their host's group and bills to their creditor's, so no table has a group column. A
caller reaches data only through:

- **id lookups** — ``user`` / ``event`` / ``bill`` below. An id from another group raises
  exactly the 404 of an unknown id, before any permission check, so a 403/409 can never reveal it.
- **listings** — which add ``users_in`` / ``events_in`` / ``bills_in`` to their WHERE (ids in
  a request body, e.g. bill participants, are checked the same way and fail like unknown ids).

Rows reached *through* a row already scoped here need nothing more: RSVPs and shares of a loaded
event or bill, a bill's event, the caller's own invites, balances over the caller's own shares.
That holds because a bill's participants and event are checked to be in its creditor's group when
it is written, and the tree never spans groups (so the manage rule and impersonation never cross).
``tests/test_isolation.py`` proves the rule for every contract operation that takes an id.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sqlalchemy import ColumnElement, Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from snc.errors import ApiError
from snc.models import Bill, Event, User


class Caller(Protocol):
    """Who is asking; ``snc.auth.Principal`` satisfies it."""

    @property
    def user_id(self) -> UUID: ...
    @property
    def path(self) -> str: ...


def group_of(path: str) -> str:
    """The root label that names a tree: ``u1.u7.u9`` → ``u1``."""
    return path.split(".", 1)[0]


def users_in(caller: Caller, node: type[User] = User) -> ColumnElement[bool]:
    """``node`` (``User`` or an alias) is in the caller's group. Uses the GiST index on path."""
    return node.path.op("<@")(group_of(caller.path))


def events_in(caller: Caller) -> ColumnElement[bool]:
    return Event.host_id.in_(select(User.id).where(users_in(caller)))


def bills_in(caller: Caller) -> ColumnElement[bool]:
    return Bill.creditor_id.in_(select(User.id).where(users_in(caller)))


async def user(db: AsyncSession, caller: Caller, user_id: UUID, *, lock: bool = False) -> User:
    return await _found(db, select(User).where(User.id == user_id, users_in(caller)), lock=lock)


async def event(db: AsyncSession, caller: Caller, event_id: UUID, *, lock: bool = False) -> Event:
    return await _found(db, select(Event).where(Event.id == event_id, events_in(caller)), lock=lock)


async def bill(db: AsyncSession, caller: Caller, bill_id: UUID, *, lock: bool = False) -> Bill:
    return await _found(db, select(Bill).where(Bill.id == bill_id, bills_in(caller)), lock=lock)


async def _found[T](db: AsyncSession, stmt: Select[T], *, lock: bool) -> T:
    # FOR UPDATE locks only the outer table's row; the membership subquery is read, not locked.
    found = (await db.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if found is None:
        raise ApiError(404, "not_found")
    return found
