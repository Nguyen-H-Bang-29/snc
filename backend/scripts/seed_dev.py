"""Seed a local dev database through the public API (password sign-ins only: no mail is sent).

    uv run python scripts/seed_dev.py --base http://127.0.0.1:8000 --password '<dev password>'

Needs the root to have that password already (PUT /me/password). Every member gets the same
password and a plus-address of the developer's inbox, so OTP mail, if ever requested, lands there.
Not idempotent: run it on a fresh database (after snc.admin create-root).
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

import httpx

COOKIE: Final = "__Host-snc_session"
INBOX_LOCAL: Final = "bangnh020900"
INBOX_DOMAIN: Final = "gmail.com"
ROOT_EMAIL: Final = f"{INBOX_LOCAL}+snc-root@{INBOX_DOMAIN}"
HCM: Final = ZoneInfo("Asia/Ho_Chi_Minh")
JSON: Final = {"content-type": "application/json"}


@dataclass(frozen=True, slots=True)
class Member:
    tag: str
    name: str
    inviter: str  # tag of the inviter ("root" for root)
    placement: str = "child"


# Inviter must appear before invitee. Peer invites land under the inviter's parent (SPEC §4).
MEMBERS: Final = [
    Member("minh", "Minh", "root"),
    Member("lan", "Lan", "root"),
    Member("tuan", "Tuấn", "root"),
    Member("ha", "Hà", "minh"),
    Member("quan", "Quân", "minh", "peer"),
    Member("duc", "Đức", "lan"),
    Member("mai", "Mai", "lan"),
    Member("phong", "Phong", "tuan"),
    Member("linh", "Linh", "ha"),
]


class Api:
    def __init__(self, base: str) -> None:
        # The session cookie is __Host- (Secure): httpx will not send it over http://, so it is
        # carried by hand per user.
        self._http = httpx.Client(base_url=base.rstrip("/") + "/api", timeout=30)
        self.tokens: dict[str, str] = {}

    def call(self, who: str | None, method: str, path: str, body: Any = None) -> Any:
        headers = dict(JSON) if method != "GET" else {}
        if who is not None:
            headers["cookie"] = f"{COOKIE}={self.tokens[who]}"
        resp = self._http.request(method, path, json=body, headers=headers)
        if resp.status_code >= 400:
            sys.exit(f"{method} {path} as {who}: {resp.status_code} {resp.text}")
        token = resp.cookies.get(COOKIE)
        return (resp.json() if resp.content else None), token

    def login(self, tag: str, email: str, password: str) -> None:
        _, token = self.call(
            None, "POST", "/auth/password/login", {"email": email, "password": password}
        )
        if not token:
            sys.exit("login set no session cookie")
        self.tokens[tag] = token


def email_of(tag: str) -> str:
    return f"{INBOX_LOCAL}+{tag}@{INBOX_DOMAIN}"


def local(days: int, hour: int, minute: int = 0) -> str:
    day = datetime.now(HCM).date() + timedelta(days=days)
    return datetime.combine(day, time(hour, minute), tzinfo=HCM).astimezone(UTC).isoformat()


def seed_tree(api: Api, password: str) -> dict[str, str]:
    ids: dict[str, str] = {}
    for m in MEMBERS:
        invite, _ = api.call(m.inviter, "POST", "/invites", {"placement": m.placement})
        result, token = api.call(
            None,
            "POST",
            "/auth/password/signup",
            {"email": email_of(m.tag), "password": password, "invite_token": invite["token"]},
        )
        if not token:
            sys.exit(f"signup of {m.tag} set no session cookie")
        api.tokens[m.tag] = token
        api.call(m.tag, "PATCH", "/me", {"display_name": m.name})
        ids[m.tag] = result["me"]["id"]
        print(f"  {m.name:<6} invited by {m.inviter} ({m.placement})")
    api.call("root", "POST", "/invites", {"placement": "child"})  # left pending
    api.call("lan", "POST", "/invites", {"placement": "child"})
    api.call("tuan", "PATCH", f"/users/{ids['phong']}", {"can_invite": False})
    return ids


def seed_events(api: Api) -> None:
    badminton, _ = api.call(
        "root", "POST", "/events",
        {"title": "Cầu lông tối thứ 3", "starts_at": local(1, 19), "location": "Sân Hoa Lư",
         "capacity": 6, "notes": "Mang vợt, cầu do Bang lo.", "repeat_weeks": 4},
    )  # fmt: skip
    for tag, guests in [("minh", 1), ("lan", 0), ("ha", 1), ("duc", 0), ("mai", 2), ("linh", 0)]:
        api.call(tag, "PUT", f"/events/{badminton['id']}/rsvp", {"guests": guests})
    # 6/6 going (Minh+1, Lan, Hà+1, Đức); Mai+2 and Linh wait.
    # If Lan leaves, first-fit promotes Linh (1 unit) past Mai (3 units).

    football, _ = api.call(
        "minh", "POST", "/events",
        {"title": "Bóng đá sân 7", "activity": "Bóng đá", "starts_at": local(3, 18, 30),
         "location": "Sân Chảo Lửa, Tân Bình", "capacity": 14},
    )  # fmt: skip
    for tag, guests in [("quan", 3), ("tuan", 2), ("root", 0), ("phong", 1)]:
        api.call(tag, "PUT", f"/events/{football['id']}/rsvp", {"guests": guests})

    coffee, _ = api.call(
        "lan", "POST", "/events",
        {"title": "Cà phê sáng chủ nhật", "activity": "Cà phê", "starts_at": local(5, 8),
         "location": "Cộng Cà Phê, Lý Tự Trọng"},
    )  # fmt: skip
    for tag in ("mai", "duc", "ha"):
        api.call(tag, "PUT", f"/events/{coffee['id']}/rsvp", {"guests": 0})

    rained, _ = api.call(
        "tuan", "POST", "/events",
        {"title": "Chạy bộ Thảo Cầm Viên", "activity": "Chạy bộ", "starts_at": local(2, 6),
         "location": "Cổng Thảo Cầm Viên"},
    )  # fmt: skip
    api.call("phong", "PUT", f"/events/{rained['id']}/rsvp", {"guests": 0})
    api.call("tuan", "POST", f"/events/{rained['id']}/cancel", {})

    last_week, _ = api.call(
        "root", "POST", "/events",
        {"title": "Cầu lông tối thứ 3", "starts_at": local(-6, 19), "location": "Sân Hoa Lư",
         "capacity": 6},
    )  # fmt: skip
    for tag in ("minh", "lan", "duc"):
        api.call(tag, "PUT", f"/events/{last_week['id']}/rsvp", {"guests": 0})
    print("  events: badminton x5 (full + waitlist), football, coffee, cancelled run, 1 past")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--password", required=True, help="root's password; reused for members")
    args = parser.parse_args()
    api = Api(args.base)
    api.login("root", ROOT_EMAIL, args.password)
    print("tree:")
    ids = seed_tree(api, args.password)
    print("events:")
    seed_events(api)
    api.call("tuan", "POST", f"/users/{ids['phong']}/cut", {})
    print("  cut: Phong (by Tuấn)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
