"""SPEC v0.18 §4 Groups: one deployment, several invite trees that cannot see each other.

The id matrix is generated from docs/openapi.yaml: every operation with an id in its path is called
by the root of tree B with tree A's ids and with random ids, and both answers must be identical.
A new operation that takes an id is picked up automatically; one with a body fails until it gets
a body in ``BODIES``. The insider call afterwards proves the ids were real, so the equality is
not vacuous.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import yaml
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from snc import isolation
from snc.models import User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user
from tests.fakes import MemoryEmailSender
from tests.test_contract import REPO_ROOT
from tests.test_otp_api import (  # noqa: F401  # outbox, relay: fixtures, used by name
    _code,  # pyright: ignore[reportPrivateUsage]
    outbox,  # pyright: ignore[reportUnusedImport]
    relay,  # pyright: ignore[reportUnusedImport]
)

pytestmark = pytest.mark.db

JSON_CT = {"content-type": "application/json"}
BANK = {"bin": "970436", "account_no": "0011001234567", "account_name": "Chu No"}
_PARAM = re.compile(r"\{(\w+)\}")


def _id_operations() -> list[tuple[str, str, str]]:
    """(operationId, METHOD, path) for every operation with an id in its path (tokens excluded:
    they are capabilities, not ids, and carry no group)."""
    doc = yaml.safe_load((REPO_ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8"))
    ops: list[tuple[str, str, str]] = []
    for path, item in doc["paths"].items():
        params = set(_PARAM.findall(path))
        if not params or "token" in params:
            continue
        for method, op in item.items():
            if method in {"get", "post", "put", "patch", "delete"}:
                ops.append((op["operationId"], method.upper(), path))
    return sorted(ops)


ID_OPS = _id_operations()


@dataclass(frozen=True, slots=True)
class World:
    root_a: User
    member_a: User
    root_b: User
    event_a: str
    bill_a: str
    invite_a: str


class Calls:
    def __init__(self, api: AsyncClient, db: AsyncSession) -> None:
        self.api, self.db = api, db

    async def as_(self, user: User) -> AsyncClient:
        self.api.cookies.set(SESSION_COOKIE, await make_session(self.db, user), domain="snc.test")
        return self.api

    async def ok(self, user: User, method: str, url: str, body: object = None) -> Any:
        resp = await (await self.as_(user)).request(method, url, json=body)
        assert resp.status_code < 300, (url, resp.text)
        return resp.json() if resp.content else None


def _draft(*users: User, **over: object) -> dict[str, object]:
    return {
        "title": "Cầu lông",
        "total_vnd": 90_000,
        "split": "equal",
        "participants": [{"user_id": str(u.id)} for u in users],
    } | over


@pytest.fixture
def calls(api: AsyncClient, db: AsyncSession) -> Calls:
    return Calls(api, db)


@pytest.fixture
async def world(db: AsyncSession, calls: Calls) -> World:
    root_a = await make_user(db, "ua")
    member_a = await make_user(db, "ua1", root_a)
    root_b = await make_user(db, "ub")
    await make_user(db, "ub1", root_b)
    for user in (root_a, root_b):
        await calls.ok(user, "PATCH", "/api/me", {"bank": BANK})
    starts = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    event = await calls.ok(
        root_a,
        "POST",
        "/api/events",
        {"title": "Cầu lông", "starts_at": starts, "location": "Sân A"},
    )
    await calls.ok(root_a, "PUT", f"/api/events/{event['id']}/rsvp", {"guests": 0})
    bill = await calls.ok(root_a, "POST", "/api/bills", _draft(root_a, member_a))
    invite = await calls.ok(root_a, "POST", "/api/invites", {"placement": "child"})
    return World(root_a, member_a, root_b, event["id"], bill["id"], invite["invite"]["id"])


def _url(path: str, w: World | None) -> str:
    """Fill path ids from tree A (``w``) or with random ids (``None``)."""
    real = {
        "/invites/": lambda: w.invite_a,
        "/users/": lambda: w.member_a.id,
        "/events/": lambda: w.event_a,
        "/bills/": lambda: w.bill_a,
    } if w else {}  # fmt: skip

    def fill(m: re.Match[str]) -> str:
        if w is None:
            return str(uuid.uuid4())
        if m.group(1) == "debtor_id":
            return str(w.member_a.id)
        prefix = next(p for p in real if path.startswith(p))
        return str(real[prefix]())

    return "/api" + _PARAM.sub(fill, path)


def _body(op: str, w: World) -> object:
    bodies: dict[str, object] = {
        "updateUser": {"can_invite": False},
        "updateEvent": {"title": "Đổi tên"},
        "repeatEvent": {"weeks": 1},
        "joinEvent": {"guests": 0},
        "replaceBill": _draft(w.root_a, w.member_a, total_vnd=80_000),
        "voidBill": {"reason": "nhầm"},
        "setShareStatus": {"status": "paid"},
    }
    return bodies.get(op)


def _shape(resp: Response) -> tuple[int, object, object, object]:
    """What a caller can learn from an answer; ``instance`` (the request path) excluded."""
    if resp.headers.get("content-type", "").startswith("application/problem+json"):
        p = resp.json()
        return resp.status_code, p.get("code"), p.get("title"), p.get("detail")
    return resp.status_code, None, None, resp.text


@pytest.mark.parametrize(("op", "method", "path"), ID_OPS, ids=[o[0] for o in ID_OPS])
async def test_other_trees_ids_answer_like_unknown_ids(
    calls: Calls, world: World, op: str, method: str, path: str
) -> None:
    doc_has_body = op in {"updateUser", "updateEvent", "repeatEvent", "joinEvent",
                          "replaceBill", "voidBill", "setShareStatus"}  # fmt: skip
    body = _body(op, world)
    assert (body is not None) == doc_has_body, f"{op}: add its body to _body()"

    headers = JSON_CT if method != "GET" else None  # SPEC §6: every mutation is JSON
    outsider = await calls.as_(world.root_b)  # a root: the manage rule alone would let it act
    foreign = await outsider.request(method, _url(path, world), json=body, headers=headers)
    unknown = await outsider.request(method, _url(path, None), json=body, headers=headers)
    insider = await (await calls.as_(world.root_a)).request(
        method, _url(path, world), json=body, headers=headers
    )

    assert _shape(foreign) == _shape(unknown)
    assert foreign.status_code == 404, foreign.text
    assert insider.status_code != 404, (op, insider.text)  # the ids are real in their own tree


def test_every_body_operation_in_the_matrix_has_a_body() -> None:
    doc = yaml.safe_load((REPO_ROOT / "docs" / "openapi.yaml").read_text(encoding="utf-8"))
    with_body = {
        op["operationId"]
        for path, item in doc["paths"].items()
        for method, op in item.items()
        if method in {"post", "put", "patch"} and "requestBody" in op and _PARAM.search(path)
        and "{token}" not in path
    }  # fmt: skip
    assert with_body == {o for o, _, _ in ID_OPS} & with_body
    assert with_body == {"updateUser", "updateEvent", "repeatEvent", "joinEvent",
                         "replaceBill", "voidBill", "setShareStatus"}  # fmt: skip


# ---------------------------------------------------------------- ids in a body
@pytest.mark.parametrize("op", ["/api/bills", "/api/bills/preview"])
async def test_body_ids_from_another_tree_fail_like_unknown_ids(
    calls: Calls, world: World, op: str
) -> None:
    b = await calls.as_(world.root_b)
    cases = [
        ({"participants": [{"user_id": str(world.member_a.id)}]},
         {"participants": [{"user_id": str(uuid.uuid4())}]}),
        ({"event_id": world.event_a}, {"event_id": str(uuid.uuid4())}),
    ]  # fmt: skip
    for foreign_over, unknown_over in cases:
        foreign = await b.post(op, json=_draft(world.root_b, **foreign_over))
        unknown = await b.post(op, json=_draft(world.root_b, **unknown_over))
        assert _shape(foreign) == _shape(unknown)
        assert foreign.status_code == 422


# ---------------------------------------------------------------- listings
@pytest.mark.parametrize(
    "url",
    ["/api/tree", "/api/users", "/api/events", "/api/bills?include_settled=true", "/api/balances",
     "/api/invites"],
)  # fmt: skip
async def test_listings_show_nothing_of_another_tree(calls: Calls, world: World, url: str) -> None:
    a_ids = {str(world.root_a.id), str(world.member_a.id), world.event_a, world.bill_a}
    seen_by_b = (await (await calls.as_(world.root_b)).get(url)).text
    seen_by_a = (await (await calls.as_(world.root_a)).get(url)).text

    assert not any(i in seen_by_b for i in a_ids)
    assert any(i in seen_by_a for i in a_ids) or url == "/api/invites"  # the listing is not empty


async def test_tree_shows_emails_to_each_root_for_its_own_tree_only(
    calls: Calls, world: World
) -> None:
    nodes = (await (await calls.as_(world.root_b)).get("/api/tree")).json()
    assert {n["display_name"] for n in nodes} == {"UB", "UB1"}
    assert all(n["email"] for n in nodes)


# ---------------------------------------------------------------- one group per person
async def test_another_trees_invite_signs_an_existing_member_into_their_own_tree(
    api: AsyncClient,
    calls: Calls,
    world: World,
    outbox: MemoryEmailSender,  # noqa: F811
) -> None:
    created = await calls.ok(world.root_a, "POST", "/api/invites", {"placement": "child"})
    token = created["url"].rsplit("/", 1)[1]
    api.cookies.clear()
    b_email = world.root_b.email
    await api.post("/api/auth/otp/request", json={"email": b_email, "invite_token": token})
    code = _code(outbox, b_email)

    resp = await api.post(
        "/api/auth/otp/verify", json={"email": b_email, "code": code, "invite_token": token}
    )

    assert resp.status_code == 200, resp.text
    assert (await api.get("/api/me")).json()["id"] == str(world.root_b.id)
    lookup = await api.get(f"/api/invites/lookup/{token}")
    assert lookup.status_code == 200  # still unredeemed, usable by someone else


def test_group_of_is_the_root_label() -> None:
    assert isolation.group_of("u1") == "u1"
    assert isolation.group_of("u1.u7.u9") == "u1"
