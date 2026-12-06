"""Operator commands.

- ``create-root EMAIL "Display name"``: the API has no way to create a root (every other user
  joins by invite). The first one starts the deployment; each further one starts another, fully
  separate group (SPEC v0.18 §4 Groups, see ``snc.isolation``).
- ``list-groups``: each root with its member count (cut members included).
- ``sweep-media [--dry-run]``: delete media objects no user references, older than 1 h
  (SPEC §4 Media storage); catches failed after-commit deletes and uploads whose transaction failed.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from snc.db import make_engine, make_sessionmaker
from snc.media import MediaStore, build_media
from snc.models import User
from snc.settings import get_settings

SWEEP_GRACE: Final = timedelta(hours=1)  # an upload is written before its row commits


async def add_root(db: AsyncSession, email: str, display_name: str) -> uuid.UUID | None:
    """A new root, i.e. a new group; None if the email already has an account (one group per
    person, SPEC v0.18 §4 Groups)."""
    if (await db.execute(select(User.id).where(User.email == email))).first():
        return None
    user_id = uuid.uuid4()
    db.add(User(id=user_id, display_name=display_name, email=email, path=f"u{user_id.hex}"))
    await db.flush()
    return user_id


async def groups(db: AsyncSession) -> list[tuple[uuid.UUID, str, str, int]]:
    """(root id, email, display name, members incl. root and cut ones), oldest group first."""
    member = aliased(User)
    rows = await db.execute(
        select(User.id, User.email, User.display_name, func.count(member.id))
        .join(member, member.path.op("<@")(User.path))
        .where(User.parent_id.is_(None))
        .group_by(User.id)
        .order_by(User.created_at, User.id)
    )
    return [(i, e, n, c) for i, e, n, c in rows]


async def _create_root(email: str, display_name: str) -> int:
    engine = make_engine(str(get_settings().database_url))
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            user_id = await add_root(db, email, display_name)
        if user_id is None:
            print("that email already has an account; nothing to do", file=sys.stderr)
            return 1
        print(f"root created: {user_id}")
        return 0
    finally:
        await engine.dispose()


async def _list_groups() -> int:
    engine = make_engine(str(get_settings().database_url))
    try:
        async with make_sessionmaker(engine)() as db:
            for root_id, email, name, members in await groups(db):
                print(f"{root_id}  {members:4d}  {name} <{email}>")
        return 0
    finally:
        await engine.dispose()


async def sweep(
    media: MediaStore, referenced: set[str], *, now: datetime, dry_run: bool
) -> list[str]:
    """Pure over its inputs (testable): the orphan keys, deleted unless ``dry_run``."""
    orphans = [
        key
        async for key, modified in media.listing()
        if key not in referenced and modified < now - SWEEP_GRACE
    ]
    if orphans and not dry_run:
        await media.remove(orphans)
    return orphans


async def sweep_media(*, dry_run: bool) -> int:
    settings = get_settings()
    engine = make_engine(str(settings.database_url))
    try:
        async with make_sessionmaker(engine)() as db:
            rows = await db.execute(select(User.pay_qr_key).where(User.pay_qr_key.is_not(None)))
            referenced = {k for k in rows.scalars() if k is not None}
        # Listed after reading the references: an object whose row commits in between is newer
        # than the grace period, so it is never taken for an orphan.
        orphans = await sweep(
            build_media(settings), referenced, now=datetime.now(UTC), dry_run=dry_run
        )
        verb = "would delete" if dry_run else "deleted"
        print(f"sweep-media: {len(referenced)} referenced, {verb} {len(orphans)} orphan(s)")
        return 0
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m snc.admin")
    sub = parser.add_subparsers(dest="command", required=True)
    root = sub.add_parser("create-root", help="insert a root user, i.e. start a group")
    root.add_argument("email")
    root.add_argument("display_name")
    sub.add_parser("list-groups", help="each root with its member count")
    sweep_p = sub.add_parser("sweep-media", help="delete unreferenced media objects (> 1 h old)")
    sweep_p.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "list-groups":
        return asyncio.run(_list_groups())
    if args.command == "sweep-media":
        dry: bool = args.dry_run
        return asyncio.run(sweep_media(dry_run=dry))
    email: str = args.email
    display_name: str = args.display_name
    if not 1 <= len(display_name) <= 40 or "@" not in email:
        parser.error("need an email and a 1-40 character display name")
    return asyncio.run(_create_root(email, display_name))


if __name__ == "__main__":
    raise SystemExit(main())
