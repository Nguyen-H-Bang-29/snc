# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx>=0.27"]
# ///
"""Seed the demo group through the public API (docs/DEMO.md). Password sign-ins only, no mail.

    uv run deploy/demo/seed_demo.py --base https://snc.sarl \\
        --root-email ROOT_EMAIL --inbox YOU@gmail.com --run demo1 \\
        --bank-bin 970436 --account-no 0123456789 --account-name 'NGUYEN VAN A'

The password is read from `SNC_DEMO_PASSWORD` (never a flag: it would land in shell history).

Preconditions:
- The demo root exists (`python -m snc.admin create-root ROOT_EMAIL NAME`, allowed any time since
  SPEC v0.18) and has signed in once and set that password in Me (A8).
- Its tree is empty: the script refuses to seed a tree that already has members, so it never mixes
  into a real group. Re-seeding means a new root (a new group) with a new `--run` tag.

Members get plus-addresses of `--inbox` (`local+<run>-<tag>@domain`) and the same password. The bank
account becomes the root's VietQR receiving account, so it must be a real one for the scan scene.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

import httpx

COOKIE: Final = "__Host-snc_session"
HCM: Final = ZoneInfo("Asia/Ho_Chi_Minh")
JSON: Final = {"content-type": "application/json"}
PASSWORD_ENV: Final = "SNC_DEMO_PASSWORD"  # noqa: S105 - the variable name, not a secret


@dataclass(frozen=True, slots=True)
class Member:
    tag: str
    name: str
    inviter: str  # tag of the inviter ("root" for the root)
    placement: str = "child"


# Inviter before invitee. Quân is a peer invite: he lands under Minh's parent (the root), SPEC §4.
MEMBERS: Final = (
    Member("lan", "Lan", "root"),  # the debtor persona on phone B
    Member("minh", "Minh", "root"),
    Member("tuan", "Tuấn", "root"),
    Member("ha", "Hà", "minh"),
    Member("quan", "Quân", "minh", "peer"),
    Member("duc", "Đức", "lan"),
    Member("mai", "Mai", "lan"),
    Member("phong", "Phong", "tuan"),
)


class Api:
    """One client, one session cookie per persona, carried by hand (__Host- cookies are Secure,
    and httpx would not send them to an http:// rehearsal server)."""

    def __init__(self, base: str) -> None:
        self._http = httpx.Client(base_url=base.rstrip("/") + "/api", timeout=30)
        self.tokens: dict[str, str] = {}

    def call(self, who: str | None, method: str, path: str, body: object = None) -> Any:
        headers = dict(JSON) if method != "GET" else {}
        if who is not None:
            headers["cookie"] = f"{COOKIE}={self.tokens[who]}"
        resp = self._http.request(method, path, json=body, headers=headers)
        if resp.status_code >= 400:
            sys.exit(f"{method} {path} as {who}: {resp.status_code} {resp.text}")
        token = resp.cookies.get(COOKIE)
        if token:
            self.tokens[who or "_new"] = token
        return resp.json() if resp.content else None

    def login(self, tag: str, email: str, password: str) -> None:
        self.call(None, "POST", "/auth/password/login", {"email": email, "password": password})
        if "_new" not in self.tokens:
            sys.exit("login set no session cookie")
        self.tokens[tag] = self.tokens.pop("_new")


def local(days: int, hour: int, minute: int = 0) -> str:
    """Wall-clock time in Asia/Ho_Chi_Minh, `days` from today, as a UTC ISO 8601 string."""
    day = datetime.now(HCM).date() + timedelta(days=days)
    return datetime.combine(day, time(hour, minute), tzinfo=HCM).astimezone(UTC).isoformat()


TUESDAY: Final = 1
# Home lists past events of the last 24 h only (frontend RECENT_WINDOW_MS): the unbilled session
# starts this long before the seed runs, so a demo within ~20 h of seeding still finds it on home.
UNBILLED_AGO: Final = timedelta(hours=2)


def on_weekday(weekday: int, hour: int, *, past: bool) -> str:
    """The next (`past=False`) or most recent (`past=True`) `weekday` (Mon = 0) strictly before or
    after today, at `hour` local time, so titles naming the day stay true whenever the seed runs."""
    today = datetime.now(HCM).date().weekday()
    days = -((today - weekday - 1) % 7 + 1) if past else (weekday - today - 1) % 7 + 1
    return local(days, hour)


def hours_ago(delta: timedelta) -> str:
    """`delta` before now, floored to the half hour, as a UTC ISO 8601 string."""
    t = datetime.now(UTC) - delta
    return t.replace(minute=t.minute - t.minute % 30, second=0, microsecond=0).isoformat()


def plus_address(inbox: str, run: str, tag: str) -> str:
    local_part, _, domain = inbox.partition("@")
    return f"{local_part}+{run}-{tag}@{domain}"


def seed_tree(api: Api, inbox: str, run: str, password: str) -> dict[str, str]:
    ids: dict[str, str] = {"root": api.call("root", "GET", "/me")["id"]}
    for m in MEMBERS:
        invite = api.call(m.inviter, "POST", "/invites", {"placement": m.placement})
        result = api.call(
            None,
            "POST",
            "/auth/password/signup",
            {
                "email": plus_address(inbox, run, m.tag),
                "password": password,
                "invite_token": invite["token"],
            },
        )
        api.tokens[m.tag] = api.tokens.pop("_new")
        api.call(m.tag, "PATCH", "/me", {"display_name": m.name})
        ids[m.tag] = result["me"]["id"]
    api.call("root", "POST", "/invites", {"placement": "child"})  # one pending invite to show
    print(f"  tree: root + {len(MEMBERS)} members, 1 pending invite")
    return ids


def join(api: Api, event_id: str, roster: list[tuple[str, int]]) -> None:
    for tag, guests in roster:
        api.call(tag, "PUT", f"/events/{event_id}/rsvp", {"guests": guests})


def seed_events(api: Api) -> dict[str, str]:
    """Upcoming Tuesday series with room for Lan's live join; last Tuesday (billed, 2 of 5 paid);
    a session 2 h ago (not billed: the live B10 scene); a football game; a cancelled run."""
    series = api.call(
        "root", "POST", "/events",
        {"title": "Cầu lông tối thứ 3", "starts_at": on_weekday(TUESDAY, 19, past=False),
         "location": "Sân Hoa Lư", "capacity": 8, "notes": "Mang vợt. Cầu đã mua.",
         "repeat_weeks": 4},
    )  # fmt: skip
    join(api, series["id"], [("root", 0), ("minh", 1), ("ha", 0), ("duc", 0), ("mai", 0)])  # 6/8

    last_week = api.call(
        "root", "POST", "/events",
        {"title": "Cầu lông tối thứ 3", "starts_at": on_weekday(TUESDAY, 19, past=True),
         "location": "Sân Hoa Lư",
         "capacity": 8},
    )  # fmt: skip
    join(
        api,
        last_week["id"],
        [("root", 0), ("lan", 0), ("minh", 1), ("ha", 0), ("duc", 0), ("quan", 0)],
    )

    saturday = api.call(
        "root", "POST", "/events",
        {"title": "Cầu lông giao lưu", "starts_at": hours_ago(UNBILLED_AGO),
         "location": "Sân Phú Thọ",
         "capacity": 8},
    )  # fmt: skip
    join(api, saturday["id"], [("root", 0), ("lan", 1), ("mai", 0), ("tuan", 0)])  # 5 units

    football = api.call(
        "minh", "POST", "/events",
        {"title": "Bóng đá sân 7", "activity": "Bóng đá", "starts_at": local(4, 18, 30),
         "location": "Sân Chảo Lửa, Tân Bình", "capacity": 14},
    )  # fmt: skip
    join(api, football["id"], [("quan", 3), ("tuan", 2), ("root", 0)])

    run = api.call(
        "tuan", "POST", "/events",
        {"title": "Chạy bộ Thảo Cầm Viên", "activity": "Chạy bộ", "starts_at": local(3, 6),
         "location": "Cổng Thảo Cầm Viên"},
    )  # fmt: skip
    api.call("tuan", "POST", f"/events/{run['id']}/cancel", {})
    print(
        "  events: series x4 (6/8 going), last Tuesday (billed), unbilled 2 h ago,"
        " football, cancelled"
    )
    return {"last_week": last_week["id"], "saturday": saturday["id"]}


# Last week's roster with guests: 7 units, 540,000 ₫ → largest remainder at 1,000 ₫ (SPEC §4 Money).
COURT_UNITS: Final = (("root", 1), ("lan", 1), ("minh", 2), ("ha", 1), ("duc", 1), ("quan", 1))


def seed_bills(api: Api, ids: dict[str, str], events: dict[str, str]) -> None:
    court = api.call(
        "root", "POST", "/bills",
        {"title": "Sân + cầu tối thứ 3", "total_vnd": 540_000, "split": "equal",
         "event_id": events["last_week"],
         "participants": [{"user_id": ids[t], "units": u} for t, u in COURT_UNITS]},
    )  # fmt: skip
    for tag in ("minh", "ha"):  # paid by the debtors themselves; Lan, Đức, Quân still owe
        api.call(tag, "PUT", f"/bills/{court['id']}/shares/{ids[tag]}/status", {"status": "paid"})

    hotpot = api.call(
        "root", "POST", "/bills",
        {"title": "Lẩu sau cầu", "total_vnd": 500_000, "split": "exact",
         "participants": [{"user_id": ids[t], "amount_vnd": a} for t, a in
                          [("lan", 150_000), ("minh", 200_000), ("mai", 150_000)]]},
    )  # fmt: skip
    for tag in ("lan", "minh"):
        api.call(tag, "PUT", f"/bills/{hotpot['id']}/shares/{ids[tag]}/status", {"status": "paid"})
    api.call(
        "root", "PUT", f"/bills/{hotpot['id']}/shares/{ids['mai']}/status", {"status": "paid"}
    )  # cash (C3)
    print(f"  bills: B{court['no']} open (2/5 paid), B{hotpot['no']} settled")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--base", default="http://127.0.0.1:8000")
    p.add_argument("--root-email", required=True)
    p.add_argument(
        "--inbox", required=True, help="members get local+<run>-<tag>@domain of this address"
    )
    p.add_argument(
        "--run", required=True, help="tag for this seeding, e.g. demo1; new tag per group"
    )
    p.add_argument("--bank-bin", required=True, help="NAPAS BIN of the root's real receiving bank")
    p.add_argument("--account-no", required=True)
    p.add_argument("--account-name", required=True)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    password = os.environ.get(PASSWORD_ENV)
    if not password:
        sys.exit(f"set {PASSWORD_ENV} (the root's password; members get the same)")
    if "@" not in args.inbox:
        sys.exit("--inbox must be an email address")
    api = Api(args.base)
    api.login("root", args.root_email, password)
    if len(api.call("root", "GET", "/tree")) > 1:
        sys.exit("refusing: this root's tree already has members (seed a fresh demo root)")
    bins = {b["bin"] for b in api.call("root", "GET", "/banks")}
    if args.bank_bin not in bins:
        sys.exit(f"--bank-bin {args.bank_bin} is not in GET /banks")
    bank = {"bin": args.bank_bin, "account_no": args.account_no, "account_name": args.account_name}
    api.call("root", "PATCH", "/me", {"bank": bank})
    print(f"seeding {args.base} as {args.run}:")
    ids = seed_tree(api, args.inbox, args.run, password)
    events = seed_events(api)
    seed_bills(api, ids, events)
    api.call("tuan", "POST", f"/users/{ids['phong']}/cut", {})
    print("  cut: Phong (by Tuấn)")
    print(f"phone B signs in as {plus_address(args.inbox, args.run, 'lan')} with the same password")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
