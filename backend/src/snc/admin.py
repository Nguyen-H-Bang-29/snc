"""Operator commands. ``uv run python -m snc.admin create-root EMAIL "Display name"``

The API has no way to create the root (every other user joins by invite), so a fresh database
needs this once before anyone can sign in.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid

from sqlalchemy import select

from snc.db import make_engine, make_sessionmaker
from snc.models import User
from snc.settings import get_settings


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m snc.admin")
    sub = parser.add_subparsers(dest="command", required=True)
    root = sub.add_parser("create-root", help="insert the root user (fresh database only)")
    root.add_argument("email")
    root.add_argument("display_name")
    args = parser.parse_args(argv)
    email: str = args.email
    display_name: str = args.display_name
    if not 1 <= len(display_name) <= 40 or "@" not in email:
        parser.error("need an email and a 1-40 character display name")
    return asyncio.run(create_root(email, display_name))


if __name__ == "__main__":
    raise SystemExit(main())
