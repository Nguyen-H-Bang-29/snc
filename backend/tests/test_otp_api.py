"""Email OTP over HTTP (SPEC §4 *OTP* and *Delivery failure*; stories A2/A3).

Fixture tree::

    u1 root
    └── u2 a
        └── u3 b

Mail goes to tests.fakes.MemoryEmailSender; no test reaches a real relay.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from snc import otp
from snc.mail.contract import EmailDeliveryError
from snc.mail.deps import get_background_sessions, get_email_sender
from snc.mail.health import FAILURES_TO_OPEN, RelayHealth
from snc.models import EmailOtp, Invite, User
from snc.settings import SESSION_COOKIE
from tests.factories import make_session, make_user
from tests.fakes import MemoryEmailSender

pytestmark = pytest.mark.db

NEWCOMER = "newcomer@example.com"
_CODE_RE = re.compile(r"\b([0-9]{6})\b")


@dataclass(frozen=True, slots=True)
class Tree:
    root: User
    a: User
    b: User


@pytest.fixture
async def tree(db: AsyncSession) -> Tree:
    root = await make_user(db, "u1")
    a = await make_user(db, "u2", root)
    b = await make_user(db, "u3", a)
    return Tree(root=root, a=a, b=b)


@pytest.fixture
def relay(app: FastAPI) -> Iterator[RelayHealth]:
    """Fresh breaker per test (the app, and so app.state, lives for the whole session)."""
    saved: RelayHealth = app.state.relay_health
    app.state.relay_health = RelayHealth()
    try:
        yield app.state.relay_health
    finally:
        app.state.relay_health = saved


@pytest.fixture
def outbox(app: FastAPI, db: AsyncSession, relay: RelayHealth) -> Iterator[MemoryEmailSender]:
    """Background sends land here. httpx's ASGITransport returns only after the app's background
    tasks finish, so tests can inspect the outbox right after the request."""
    sender = MemoryEmailSender()
    background = async_sessionmaker(
        bind=db.bind, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    app.dependency_overrides[get_email_sender] = lambda: sender
    app.dependency_overrides[get_background_sessions] = lambda: background
    try:
        yield sender
    finally:
        app.dependency_overrides.pop(get_email_sender, None)
        app.dependency_overrides.pop(get_background_sessions, None)


def _code(outbox: MemoryEmailSender, to: str) -> str:
    match = _CODE_RE.search(outbox.last_to(to).text)
    assert match is not None
    return match.group(1)


async def _request(api: AsyncClient, email: str, invite: str | None = None) -> Response:
    body: dict[str, str] = {"email": email}
    if invite is not None:
        body["invite_token"] = invite
    return await api.post("/api/auth/otp/request", json=body)


async def _verify(api: AsyncClient, email: str, code: str, invite: str | None = None) -> Response:
    body: dict[str, str] = {"email": email, "code": code}
    if invite is not None:
        body["invite_token"] = invite
    return await api.post("/api/auth/otp/verify", json=body)


async def _invite(api: AsyncClient, db: AsyncSession, inviter: User, placement: str) -> str:
    api.cookies.set(SESSION_COOKIE, await make_session(db, inviter), domain="snc.test")
    resp = await api.post("/api/invites", json={"placement": placement})
    assert resp.status_code == 201, resp.text
    api.cookies.clear()
    url: str = resp.json()["url"]
    return urlsplit(url).path.removeprefix("/i/")


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 10**6:06d}"


# ---------------------------------------------------------------- existing members
async def test_member_signs_in_with_mailed_code(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    assert (await _request(api, tree.a.email)).status_code == 204
    resp = await _verify(api, tree.a.email, _code(outbox, tree.a.email))

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_new"] is False
    assert body["me"]["id"] == str(tree.a.id)
    assert body["me"]["email_verified"] is True
    assert SESSION_COOKIE in resp.cookies
    me = await api.get("/api/me")
    assert me.status_code == 200
    assert me.json()["id"] == str(tree.a.id)


async def test_email_match_is_case_insensitive(
    api: AsyncClient, tree: Tree, outbox: MemoryEmailSender
) -> None:
    await _request(api, tree.a.email.upper())
    match = _CODE_RE.search(outbox.outbox[-1].text)
    assert match is not None
    code = match.group(1)
    assert (await _verify(api, tree.a.email, code)).status_code == 200


async def test_code_is_single_use(api: AsyncClient, tree: Tree, outbox: MemoryEmailSender) -> None:
    await _request(api, tree.a.email)
    code = _code(outbox, tree.a.email)
    assert (await _verify(api, tree.a.email, code)).status_code == 200
    resp = await _verify(api, tree.a.email, code)
    assert resp.status_code == 400
    assert resp.json()["code"] == "otp_invalid"


async def test_new_code_supersedes_the_old_one(
    api: AsyncClient, tree: Tree, outbox: MemoryEmailSender
) -> None:
    await _request(api, tree.a.email)
    first = _code(outbox, tree.a.email)
    await _request(api, tree.a.email)
    second = _code(outbox, tree.a.email)
    if first != second:
        assert (await _verify(api, tree.a.email, first)).status_code == 400
    assert (await _verify(api, tree.a.email, second)).status_code == 200


async def test_expired_code_is_rejected(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    await _request(api, tree.a.email)
    await db.execute(update(EmailOtp).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    resp = await _verify(api, tree.a.email, _code(outbox, tree.a.email))
    assert resp.status_code == 400
    assert resp.json()["code"] == "otp_invalid"


async def test_five_wrong_attempts_burn_the_code(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    await _request(api, tree.a.email)
    code = _code(outbox, tree.a.email)
    for _ in range(otp.MAX_ATTEMPTS):
        assert (await _verify(api, tree.a.email, _wrong(code))).status_code == 400

    resp = await _verify(api, tree.a.email, code)

    assert resp.status_code == 400
    assert resp.json()["code"] == "otp_invalid"
    attempts = await db.scalar(select(EmailOtp.attempts).where(EmailOtp.email == tree.a.email))
    assert attempts == otp.MAX_ATTEMPTS


async def test_cut_member_gets_no_code(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    await db.execute(update(User).where(User.id == tree.a.id).values(revoked_at=datetime.now(UTC)))
    assert (await _request(api, tree.b.email)).status_code == 204  # b is cut via ancestor a
    assert outbox.outbox == []


async def test_code_never_appears_in_the_database(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    await _request(api, tree.a.email)
    code = _code(outbox, tree.a.email)
    stored = await db.scalar(select(EmailOtp.code_hash).where(EmailOtp.email == tree.a.email))
    assert stored is not None
    assert code.encode() not in stored
    assert len(stored) == 32


# ---------------------------------------------------------------- unknown emails
async def test_unknown_email_gets_204_and_no_mail(
    api: AsyncClient, tree: Tree, outbox: MemoryEmailSender
) -> None:
    assert (await _request(api, NEWCOMER)).status_code == 204
    assert outbox.outbox == []
    resp = await _verify(api, NEWCOMER, "123456")
    assert resp.status_code == 400
    assert resp.json()["code"] == "otp_invalid"


async def test_bogus_invite_sends_nothing(
    api: AsyncClient, tree: Tree, outbox: MemoryEmailSender
) -> None:
    assert (await _request(api, NEWCOMER, invite="not-a-token")).status_code == 204
    assert outbox.outbox == []


# ---------------------------------------------------------------- invites
async def test_child_invite_creates_user_under_inviter(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    token = await _invite(api, db, tree.a, "child")
    assert (await _request(api, NEWCOMER, invite=token)).status_code == 204

    resp = await _verify(api, NEWCOMER, _code(outbox, NEWCOMER), invite=token)

    assert resp.status_code == 200, resp.text
    assert resp.json()["is_new"] is True
    assert resp.json()["me"]["display_name"] == "newcomer"
    user = await db.scalar(select(User).where(User.email == NEWCOMER))
    assert user is not None
    assert (user.parent_id, user.invited_by) == (tree.a.id, tree.a.id)
    assert user.path.startswith(tree.a.path + ".")
    assert user.path.count(".") == 2
    assert user.email_verified_at is not None
    invite = await db.get(Invite, user.invite_id)
    assert invite is not None
    assert invite.inviter_id == tree.a.id


async def test_peer_invite_places_user_under_inviters_parent(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    token = await _invite(api, db, tree.b, "peer")
    await _request(api, NEWCOMER, invite=token)

    resp = await _verify(api, NEWCOMER, _code(outbox, NEWCOMER), invite=token)

    assert resp.status_code == 200, resp.text
    user = await db.scalar(select(User).where(User.email == NEWCOMER))
    assert user is not None
    assert (user.parent_id, user.invited_by) == (tree.a.id, tree.b.id)


async def test_invite_is_reusable_until_revoked(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    """SPEC v0.23: a second person gets a code and joins with the same link; after a revoke the
    request still answers 204 but sends nothing."""
    second, third = "second@example.com", "third@example.com"
    token = await _invite(api, db, tree.a, "child")
    await _request(api, NEWCOMER, invite=token)
    assert (await _verify(api, NEWCOMER, _code(outbox, NEWCOMER), invite=token)).status_code == 200
    api.cookies.clear()

    assert (await _request(api, second, invite=token)).status_code == 204
    joined = await _verify(api, second, _code(outbox, second), invite=token)
    api.cookies.clear()
    await db.execute(update(Invite).values(revoked_at=func.now()))
    late = await _request(api, third, invite=token)

    assert (joined.status_code, joined.json()["is_new"]) == (200, True)
    assert late.status_code == 204
    assert all(m.to != third for m in outbox.outbox)


async def test_code_without_invite_cannot_create_account(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    token = await _invite(api, db, tree.a, "child")
    await _request(api, NEWCOMER, invite=token)

    resp = await _verify(api, NEWCOMER, _code(outbox, NEWCOMER))

    assert resp.status_code == 400
    assert resp.json()["code"] == "invite_invalid"


async def test_invite_from_cut_inviter_sends_nothing(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    token = await _invite(api, db, tree.b, "child")
    await db.execute(update(User).where(User.id == tree.a.id).values(revoked_at=datetime.now(UTC)))
    await _request(api, NEWCOMER, invite=token)
    assert outbox.outbox == []


async def test_existing_member_with_invite_signs_in_and_leaves_invite_unused(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    token = await _invite(api, db, tree.a, "child")
    await _request(api, tree.b.email, invite=token)

    resp = await _verify(api, tree.b.email, _code(outbox, tree.b.email), invite=token)

    assert resp.status_code == 200
    assert resp.json()["is_new"] is False
    assert await db.scalar(select(func.count()).where(User.invite_id.is_not(None))) == 0


# ---------------------------------------------------------------- rate limit
@pytest.mark.parametrize("known", [True, False], ids=["member", "unknown"])
async def test_sixth_request_in_an_hour_is_429_for_any_email(
    api: AsyncClient, tree: Tree, outbox: MemoryEmailSender, *, known: bool
) -> None:
    email = tree.a.email if known else NEWCOMER
    for _ in range(otp.SENDS_PER_WINDOW):
        assert (await _request(api, email)).status_code == 204

    resp = await _request(api, email)

    assert resp.status_code == 429
    assert resp.json()["code"] == "rate_limited"
    assert 3500 <= int(resp.headers["Retry-After"]) <= 3601


async def test_requests_older_than_an_hour_do_not_count(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    for _ in range(otp.SENDS_PER_WINDOW):
        await _request(api, tree.a.email)
    await db.execute(update(EmailOtp).values(created_at=datetime.now(UTC) - timedelta(hours=1)))
    assert (await _request(api, tree.a.email)).status_code == 204


# ---------------------------------------------------------------- delivery (SPEC v0.10)
async def _rows(db: AsyncSession, email: str) -> int | None:
    return await db.scalar(select(func.count()).where(EmailOtp.email == email))


async def test_transient_failure_is_silent_and_refunds_the_budget(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    outbox.fail_next.append(EmailDeliveryError("down", permanent=False))

    resp = await _request(api, tree.a.email)

    assert resp.status_code == 204
    assert outbox.outbox == []
    assert await _rows(db, tree.a.email) == 0


async def test_permanent_rejection_keeps_the_row(
    api: AsyncClient, db: AsyncSession, tree: Tree, outbox: MemoryEmailSender
) -> None:
    outbox.rejected.add(tree.a.email)
    assert (await _request(api, tree.a.email)).status_code == 204
    assert await _rows(db, tree.a.email) == 1


@pytest.mark.parametrize("known", [True, False], ids=["member", "unknown"])
async def test_known_down_relay_is_503_for_every_email(
    api: AsyncClient, tree: Tree, outbox: MemoryEmailSender, *, known: bool
) -> None:
    outbox.fail_next.extend(
        EmailDeliveryError("down", permanent=False) for _ in range(FAILURES_TO_OPEN)
    )
    for _ in range(FAILURES_TO_OPEN):
        assert (await _request(api, tree.a.email)).status_code == 204

    resp = await _request(api, tree.b.email if known else NEWCOMER)

    assert resp.status_code == 503
    assert resp.json()["code"] == "email_unavailable"
    assert 1 <= int(resp.headers["Retry-After"]) <= 300


async def test_relay_recovers_after_a_successful_probe(
    api: AsyncClient, tree: Tree, outbox: MemoryEmailSender, relay: RelayHealth
) -> None:
    long_ago = datetime.now(UTC) - timedelta(minutes=10)
    for _ in range(FAILURES_TO_OPEN):
        relay.record_transient_failure(long_ago)  # window passed: half-open

    assert (await _request(api, tree.a.email)).status_code == 204
    assert outbox.last_to(tree.a.email)
    assert relay.retry_after(datetime.now(UTC)) is None
