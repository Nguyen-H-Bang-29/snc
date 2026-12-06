"""Bills (SPEC §3 C1-C8; §4 Money, Payment status, History, VietQR, payment-method invariant)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

import pytest
from httpx import AsyncClient, Response
from PIL import Image
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from snc.models import BillLog, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user

pytestmark = pytest.mark.db

JSON_CT = {"content-type": "application/json"}
BANK = {"bin": "970436", "account_no": "0011001234567", "account_name": "Chủ Nợ"}


@dataclass(frozen=True, slots=True)
class People:
    cred: User
    a: User
    b: User
    c: User


@pytest.fixture
async def people(db: AsyncSession) -> People:
    root = await make_user(db, "u1")
    p = People(
        cred=root,
        a=await make_user(db, "u2", root),
        b=await make_user(db, "u3", root),
        c=await make_user(db, "u4", root),
    )
    p.a.display_name = "Nguyễn Thị Ánh Đào"
    await db.flush()
    return p


class Api:
    def __init__(self, api: AsyncClient, db: AsyncSession) -> None:
        self._api, self._db = api, db

    async def as_(self, user: User) -> AsyncClient:
        self._api.cookies.set(SESSION_COOKIE, await make_session(self._db, user), domain="snc.test")
        return self._api

    async def with_bank(self, user: User) -> None:
        resp = await (await self.as_(user)).patch("/api/me", json={"bank": BANK})
        assert resp.status_code == 200, resp.text

    async def create(self, user: User, draft: dict[str, Any]) -> dict[str, Any]:
        resp = await (await self.as_(user)).post("/api/bills", json=draft)
        assert resp.status_code == 201, resp.text
        out: dict[str, Any] = resp.json()
        return out

    async def status(self, user: User, bill: str, debtor: User, status: str) -> Response:
        return await (await self.as_(user)).put(
            f"/api/bills/{bill}/shares/{debtor.id}/status", json={"status": status}
        )


@pytest.fixture
def c(api: AsyncClient, db: AsyncSession) -> Api:
    return Api(api, db)


def draft(*users: User, total: int = 100_500, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "Cầu lông T7",
        "total_vnd": total,
        "split": "equal",
        "participants": [{"user_id": str(u.id)} for u in users],
    }
    return body | over


def _amounts(bill: dict[str, Any]) -> dict[str, int]:
    return {s["debtor"]["id"]: s["amount_vnd"] for s in bill["shares"]}


# ---------------------------------------------------------------- create / preview
async def test_create_splits_by_largest_remainder_and_logs(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.cred, people.a, people.b))

    assert _amounts(bill) == {
        str(people.cred.id): 34_000,
        str(people.a.id): 33_000,
        str(people.b.id): 33_000,
    }
    assert bill["creditor_residue_vnd"] == 500
    assert sum(_amounts(bill).values()) + bill["creditor_residue_vnd"] == bill["total_vnd"]
    own = next(s for s in bill["shares"] if s["is_creditor"])
    assert own["status"] == "paid"
    assert bill["shares"][0]["is_creditor"] is True
    assert (bill["state"], bill["paid_count"], bill["share_count"]) == ("open", 0, 2)
    assert bill["editable"] is True
    assert [e["kind"] for e in bill["log"]] == ["created"]
    assert bill["log"][0]["payload"]["draft"]["total_vnd"] == 100_500


async def test_creditor_not_selected_splits_among_others(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    body = draft(people.a, people.b, total=90_000)
    body["participants"][0]["units"] = 2
    bill = await c.create(people.cred, body)
    assert _amounts(bill) == {str(people.a.id): 60_000, str(people.b.id): 30_000}
    assert bill["my_share"] is None


async def test_preview_matches_create_and_writes_nothing(
    c: Api, people: People, db: AsyncSession
) -> None:
    api = await c.as_(people.cred)
    resp = await api.post("/api/bills/preview", json=draft(people.cred, people.a, people.b))
    assert resp.status_code == 200, resp.text
    assert [s["amount_vnd"] for s in resp.json()["shares"]] == [34_000, 33_000, 33_000]
    assert [s["is_creditor"] for s in resp.json()["shares"]] == [True, False, False]
    assert resp.json()["creditor_residue_vnd"] == 500
    assert (await db.execute(select(func.count()).select_from(BillLog))).scalar() == 0


async def test_create_without_payment_method_is_409(c: Api, people: People) -> None:
    resp = await (await c.as_(people.cred)).post("/api/bills", json=draft(people.a))
    assert (resp.status_code, resp.json()["code"]) == (409, "creditor_no_payment")


@pytest.mark.parametrize(
    "case", ["exact-sum", "cut-member", "unknown-event", "amount-on-equal", "duplicate"]
)
async def test_bad_drafts_are_422(c: Api, people: People, db: AsyncSession, case: str) -> None:
    await c.with_bank(people.cred)
    body = draft(people.a, people.b, total=100_000)
    match case:
        case "exact-sum":
            body["split"] = "exact"
            body["participants"][0]["amount_vnd"] = 60_000
            body["participants"][1]["amount_vnd"] = 30_000
        case "cut-member":
            await db.execute(
                update(User).where(User.id == people.b.id).values(revoked_at=func.now())
            )
        case "unknown-event":
            body["event_id"] = "00000000-0000-4000-8000-000000000000"
        case "amount-on-equal":
            body["participants"][0]["amount_vnd"] = 1_000
        case _:
            body["participants"].append({"user_id": str(people.a.id)})
    resp = await (await c.as_(people.cred)).post("/api/bills", json=body)
    assert (resp.status_code, resp.json()["code"]) == (422, "validation_failed")


async def test_exact_split(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    body = draft(people.a, people.b, total=100_000, split="exact")
    body["participants"][0]["amount_vnd"] = 70_500
    body["participants"][1]["amount_vnd"] = 29_500
    bill = await c.create(people.cred, body)
    assert _amounts(bill) == {str(people.a.id): 70_500, str(people.b.id): 29_500}
    assert bill["creditor_residue_vnd"] == 0


# ---------------------------------------------------------------- status
async def test_debtor_marks_paid_then_bill_settles_and_balances_drop(
    c: Api, people: People
) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.cred, people.a, people.b))
    owed = (await (await c.as_(people.cred)).get("/api/balances")).json()
    assert owed["owed_vnd"] == 66_000

    r1 = await c.status(people.a, bill["id"], people.a, "paid")
    assert r1.status_code == 200, r1.text
    assert r1.json()["my_share"]["status"] == "paid"
    assert r1.json()["editable"] is False
    again = await c.status(people.a, bill["id"], people.a, "paid")
    assert [e["kind"] for e in again.json()["log"]] == ["created", "share_paid"]  # no-op

    r2 = await c.status(people.cred, bill["id"], people.b, "paid")  # C3: cash
    done = r2.json()
    assert (done["state"], done["paid_count"]) == ("settled", 2)
    paid_b = next(s for s in done["shares"] if s["debtor"]["id"] == str(people.b.id))
    assert paid_b["status_set_by"]["id"] == str(people.cred.id)
    assert done["log"][-1]["debtor"]["id"] == str(people.b.id)
    assert (await (await c.as_(people.cred)).get("/api/balances")).json()["owed_vnd"] == 0


async def test_status_rules(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.cred, people.a, people.b))
    other = await c.status(people.b, bill["id"], people.a, "paid")
    assert (other.status_code, other.json()["code"]) == (403, "not_share_party")
    outsider = await c.status(people.c, bill["id"], people.c, "paid")
    assert outsider.status_code == 404
    own = await c.status(people.cred, bill["id"], people.cred, "unpaid")
    assert (own.status_code, own.json()["code"]) == (409, "creditor_share_immutable")


# ---------------------------------------------------------------- replace / void
async def test_replace_recomputes_and_logs_before_after(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.a, people.b, total=100_000))
    resp = await (await c.as_(people.cred)).put(
        f"/api/bills/{bill['id']}", json=draft(people.a, people.b, people.c, total=90_000)
    )
    assert resp.status_code == 200, resp.text
    out = resp.json()
    assert set(_amounts(out).values()) == {30_000}
    assert out["no"] == bill["no"]
    edited = out["log"][-1]
    assert edited["kind"] == "edited"
    assert (edited["payload"]["before"]["total_vnd"], edited["payload"]["after"]["total_vnd"]) == (
        100_000,
        90_000,
    )


async def test_replace_locked_once_a_debtor_paid_and_creditor_only(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.cred, people.a))
    url = f"/api/bills/{bill['id']}"
    not_mine = await (await c.as_(people.a)).put(url, json=draft(people.a))
    assert not_mine.status_code == 403
    moved = await (await c.as_(people.cred)).put(
        url, json=draft(people.a) | {"event_id": "00000000-0000-4000-8000-000000000000"}
    )
    assert moved.status_code == 422
    await c.status(people.a, bill["id"], people.a, "paid")
    locked = await (await c.as_(people.cred)).put(url, json=draft(people.a))
    assert (locked.status_code, locked.json()["code"]) == (409, "bill_locked")


async def test_void_keeps_bill_readable_and_frees_the_payment_method(
    c: Api, people: People
) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.a))
    api = await c.as_(people.cred)
    blocked = await api.patch("/api/me", json={"bank": None})
    assert blocked.json()["code"] == "payment_method_in_use"

    resp = await api.post(f"/api/bills/{bill['id']}/void", json={"reason": "nhầm"})
    assert resp.status_code == 200, resp.text
    assert (resp.json()["state"], resp.json()["log"][-1]["payload"]) == (
        "voided",
        {"reason": "nhầm"},
    )
    assert (await api.patch("/api/me", json={"bank": None})).status_code == 200
    again = await api.post(f"/api/bills/{bill['id']}/void", json={})
    assert (again.status_code, again.json()["code"]) == (409, "bill_voided")
    paid = await c.status(people.a, bill["id"], people.a, "paid")
    assert (paid.status_code, paid.json()["code"]) == (409, "bill_voided")
    assert (await (await c.as_(people.c)).get(f"/api/bills/{bill['id']}")).status_code == 200


async def test_reopening_a_settled_bill_needs_a_payment_method(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.a))
    await c.status(people.a, bill["id"], people.a, "paid")
    removed = await (await c.as_(people.cred)).patch("/api/me", json={"bank": None})
    assert removed.status_code == 200  # settled: nothing open

    reopen = await c.status(people.a, bill["id"], people.a, "unpaid")

    assert (reopen.status_code, reopen.json()["code"]) == (409, "creditor_no_payment")
    pay = await (await c.as_(people.a)).get(f"/api/bills/{bill['id']}/shares/{people.a.id}/payment")
    assert (pay.status_code, pay.json()["code"]) == (409, "creditor_no_payment")


# ---------------------------------------------------------------- list
async def test_list_mine_open_by_default_with_cursor(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    first = await c.create(people.cred, draft(people.a))
    second = await c.create(people.cred, draft(people.a, people.b))
    await c.create(people.cred, draft(people.b))  # not a's
    await c.status(people.a, first["id"], people.a, "paid")  # settled

    api = await c.as_(people.a)
    open_ = (await api.get("/api/bills")).json()
    assert [b["id"] for b in open_["items"]] == [second["id"]]
    page1 = (await api.get("/api/bills", params={"include_settled": "true", "limit": 1})).json()
    assert [b["id"] for b in page1["items"]] == [second["id"]]
    page2 = (
        await api.get(
            "/api/bills",
            params={"include_settled": "true", "limit": 1, "cursor": page1["next_cursor"]},
        )
    ).json()
    assert [b["id"] for b in page2["items"]] == [first["id"]]
    assert page2["next_cursor"] is None
    assert page2["items"][0]["state"] == "settled"
    bad = await api.get("/api/bills", params={"cursor": "not*a*cursor"})
    assert bad.status_code == 422


# ---------------------------------------------------------------- payment
async def test_payment_is_vietqr_with_memo_from_the_debtor_name(c: Api, people: People) -> None:
    await c.with_bank(people.cred)
    bill = await c.create(people.cred, draft(people.a, people.b, total=100_000))
    resp = await (await c.as_(people.a)).get(
        f"/api/bills/{bill['id']}/shares/{people.a.id}/payment"
    )
    assert resp.status_code == 200, resp.text
    p = resp.json()
    assert p["method"] == "vietqr"
    assert p["memo"] == f"SNC B{bill['no']} NGUYEN THI ANH DAO"[:25].rstrip()
    assert p["amount_vnd"] == 50_000
    assert p["vietqr"]["account_name"] == "CHU NO"
    assert "540550000" in p["vietqr"]["payload"]  # tag 54, len 05, 50000
    assert p["memo"] in p["vietqr"]["payload"]
    other = await (await c.as_(people.b)).get(
        f"/api/bills/{bill['id']}/shares/{people.a.id}/payment"
    )
    assert other.status_code == 403


async def test_payment_falls_back_to_the_image(c: Api, people: People) -> None:
    out = io.BytesIO()
    Image.new("RGB", (4, 4), (0, 0, 0)).save(out, format="PNG")
    png = out.getvalue()
    up = await (await c.as_(people.cred)).put(
        "/api/me/pay-qr", content=png, headers={"content-type": "image/png"}
    )
    assert up.status_code == 200, up.text
    url = up.json()["pay_qr_url"]
    bill = await c.create(people.cred, draft(people.a))
    p = (
        await (await c.as_(people.cred)).get(
            f"/api/bills/{bill['id']}/shares/{people.a.id}/payment"
        )
    ).json()
    assert (p["method"], p["vietqr"]) == ("image", None)
    assert p["image_url"] == url
