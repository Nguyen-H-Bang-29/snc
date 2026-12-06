"""Operator commands.

- ``create-root EMAIL "Display name"``: the API has no way to create the root (every other user
  joins by invite), so a fresh database needs this once before anyone can sign in.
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

from sqlalchemy import select

from snc.db import make_engine, make_sessionmaker
from snc.media import MediaStore, build_media
from snc.models import User
from snc.settings import get_settings

SWEEP_GRACE: Final = timedelta(hours=1)  # an upload is written before its row commits


async def create_root(email: str, display_name: str) -> int:
    engine = make_engine(str(get_settings().database_url))
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            if (await db.execute(select(User.id).where(User.parent_id.is_(None)))).first():
                print("a root user already exists; nothing to do", file=sys.stderr)
                return 1
            user_id = uuid.uuid4()
            db.add(User(id=user_id, display_name=display_name, email=email, path=f"u{user_id.hex}"))
        print(f"root created: {user_id}")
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
    root = sub.add_parser("create-root", help="insert the root user (fresh database only)")
    root.add_argument("email")
    root.add_argument("display_name")
    sweep_p = sub.add_parser("sweep-media", help="delete unreferenced media objects (> 1 h old)")
    sweep_p.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "sweep-media":
        dry: bool = args.dry_run
        return asyncio.run(sweep_media(dry_run=dry))
    email: str = args.email
    display_name: str = args.display_name
    if not 1 <= len(display_name) <= 40 or "@" not in email:
        parser.error("need an email and a 1-40 character display name")
    return asyncio.run(create_root(email, display_name))


if __name__ == "__main__":
    raise SystemExit(main())
