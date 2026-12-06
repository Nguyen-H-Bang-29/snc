"""auth, me, invites, tree, users."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from snc import (
    impersonation,
    invites,
    isolation,
    otp,
    password_auth,
    password_reset,
    pay_methods,
    qrimage,
    tree,
)
from snc.auth import (
    CurrentUser,
    Principal,
    clear_impersonator_cookie,
    clear_session_cookie,
    end_other_sessions,
    end_session,
    end_sessions,
    issue_session,
    set_session_cookie,
)
from snc.client_ip import ip_budget
from snc.db import DbSession
from snc.errors import ApiError, problem_response
from snc.mail.deps import BackgroundSessions, Mailer, Relay
from snc.media import Media, MediaStore
from snc.models import VI_COLLATION, User
from snc.ratelimit import SlidingWindow
from snc.routers._common import AppSettings, not_implemented
from snc.schemas.common import UserRef
from snc.schemas.identity import (
    Impersonation,
    Invite,
    InviteCreate,
    InviteCreated,
    InvitePublic,
    LoginResult,
    Me,
    MePatch,
    OtpRequest,
    OtpVerify,
    PasswordLogin,
    PasswordResetCreated,
    PasswordResetInfo,
    PasswordResetRedeem,
    PasswordSet,
    PasswordSignup,
    TreeNode,
    UserPatch,
)
from snc.settings import IMPERSONATOR_COOKIE, SESSION_COOKIE, Settings
from snc.tree import active_clause

router = APIRouter()


async def _me(db: AsyncSession, me: Principal) -> User:
    user = await db.get(User, me.user_id)
    if user is None:  # deleted between auth and here; users are never deleted in v1
        raise ApiError(401, "unauthenticated")
    return user


def _me_view(user: User, me: Principal, media: MediaStore) -> Me:
    """``Me`` with the impersonation banner data (SPEC §4 Impersonation)."""
    by = me.impersonator
    return _me_of(
        user,
        media,
        None if by is None else UserRef(id=by.user_id, display_name=by.display_name, active=True),
    )


def _me_of(user: User, media: MediaStore, impersonated_by: UserRef | None = None) -> Me:
    return Me.from_user(
        user, pay_qr_url=media.url(user.pay_qr_key), impersonated_by=impersonated_by
    )


async def _read_capped(request: Request, limit: int) -> bytes:
    """Read a raw body; 413 as soon as it passes ``limit`` (buffers at most limit + 1 chunk)."""
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise ApiError(413, "payload_too_large")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise ApiError(413, "payload_too_large")
    return bytes(buf)


def _failures(request: Request) -> SlidingWindow:
    limiter: SlidingWindow = request.app.state.login_failures
    return limiter


def _require_google(settings: Settings) -> None:
    """SPEC v0.11 §4: Google is optional; unconfigured → both routes 404 not_found."""
    if not settings.google_client_id:
        raise ApiError(404, "not_found", "Google sign-in is not configured.")


# ---------------------------------------------------------------- auth
@router.post(
    "/auth/otp/request",
    tags=["auth"],
    operation_id="requestOtp",
    dependencies=[Depends(ip_budget)],
    status_code=204,
    response_class=Response,
)
async def request_otp(
    body: OtpRequest,
    db: DbSession,
    mailer: Mailer,
    relay: Relay,
    sessions: BackgroundSessions,
    background: BackgroundTasks,
) -> None:
    # Background tasks run after the response, and DbSession commits before it (scope="function"),
    # so the code row exists before its mail can arrive.
    pending = await otp.request_code(db, relay, body.email, body.invite_token)
    if pending is not None:
        background.add_task(otp.deliver, pending, mailer, relay, sessions)


@router.post(
    "/auth/otp/verify", tags=["auth"], operation_id="verifyOtp", dependencies=[Depends(ip_budget)]
)
async def verify_otp(
    body: OtpVerify, db: DbSession, response: Response, media: Media
) -> LoginResult:
    if not await otp.check_code(db, body.email, body.code):
        await db.commit()  # keep the attempt count; the error below would roll it back
        raise ApiError(400, "otp_invalid")
    result = await otp.sign_in_or_join(db, body.email, body.invite_token)
    await issue_session(db, response, result.user.id)
    return LoginResult(me=_me_of(result.user, media), is_new=result.is_new)


@router.get(
    "/auth/google/start",
    tags=["auth"],
    operation_id="googleStart",
    status_code=302,
    response_class=RedirectResponse,
)
async def google_start(settings: AppSettings, invite: str | None = None) -> RedirectResponse:
    _require_google(settings)
    not_implemented()


@router.get(
    "/auth/google/callback",
    tags=["auth"],
    operation_id="googleCallback",
    status_code=302,
    response_class=RedirectResponse,
)
async def google_callback(
    db: DbSession,
    settings: AppSettings,
    state: str,
    code: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    _require_google(settings)
    not_implemented()


@router.post(
    "/auth/password/login",
    tags=["auth"],
    operation_id="passwordLogin",
    dependencies=[Depends(ip_budget)],
)
async def password_login(
    body: PasswordLogin, db: DbSession, response: Response, request: Request, media: Media
) -> LoginResult:
    user = await password_auth.login(db, _failures(request), body.email, body.password)
    await issue_session(db, response, user.id)
    return LoginResult(me=_me_of(user, media), is_new=False)


@router.post(
    "/auth/password/signup",
    tags=["auth"],
    operation_id="passwordSignup",
    dependencies=[Depends(ip_budget)],
    status_code=201,
)
async def password_signup(
    body: PasswordSignup, db: DbSession, response: Response, media: Media
) -> LoginResult:
    user = await password_auth.signup(db, body.email, body.password, body.invite_token)
    await issue_session(db, response, user.id)
    return LoginResult(me=_me_of(user, media), is_new=True)


@router.get("/auth/password-reset/{token}", tags=["auth"], operation_id="lookupPasswordReset")
async def lookup_password_reset(token: str, db: DbSession, response: Response) -> PasswordResetInfo:
    # The token is in the URL (SPEC route): keep it out of caches and Referer headers.
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    view = await password_reset.lookup(db, token)
    return PasswordResetInfo(
        display_name=view.user.display_name,
        created_by=view.created_by_name,
        expires_at=view.expires_at,
    )


@router.post("/auth/password-reset", tags=["auth"], operation_id="redeemPasswordReset")
async def redeem_password_reset(
    body: PasswordResetRedeem, db: DbSession, response: Response, media: Media
) -> LoginResult:
    user = await password_reset.redeem(db, body.token, body.new_password)
    await end_sessions(db, user.id)
    await issue_session(db, response, user.id)
    return LoginResult(me=_me_of(user, media), is_new=False)


@router.post(
    "/auth/logout", tags=["auth"], operation_id="logout", status_code=204, response_class=Response
)
async def logout(me: CurrentUser, db: DbSession, response: Response) -> None:
    impersonation.forbid(me)  # SPEC §4: Thoát (endImpersonation), not logout
    await end_session(db, me.session_hash)
    clear_session_cookie(response)
    clear_impersonator_cookie(response)


# ---------------------------------------------------------------- me
@router.get("/me", tags=["me"], operation_id="getMe")
async def get_me(me: CurrentUser, db: DbSession, media: Media) -> Me:
    return _me_view(await _me(db, me), me, media)


@router.patch("/me", tags=["me"], operation_id="updateMe")
async def update_me(body: MePatch, me: CurrentUser, db: DbSession, media: Media) -> Me:
    if "bank" in body.model_fields_set:
        impersonation.forbid(me)  # SPEC §4: never redirect a member's payments
        await pay_methods.set_bank(db, me.user_id, body.bank)
    user = await _me(db, me)
    if body.display_name is not None:
        user.display_name = body.display_name
        await db.flush()
    return _me_view(user, me, media)


@router.put(
    "/me/password",
    tags=["me"],
    operation_id="setPassword",
    status_code=204,
    response_class=Response,
)
async def set_password(body: PasswordSet, me: CurrentUser, db: DbSession, request: Request) -> None:
    impersonation.forbid(me)
    user = await _me(db, me)
    await password_auth.change(
        db, _failures(request), user, body.current_password, body.new_password
    )
    await end_other_sessions(db, user.id, keep=me.session_hash)


@router.put(
    "/me/pay-qr",
    tags=["me"],
    operation_id="putPayQr",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                t: {"schema": {"type": "string", "contentMediaType": t}}
                for t in ("image/png", "image/jpeg")
            },
        }
    },
)
async def put_pay_qr(
    request: Request, me: CurrentUser, db: DbSession, media: Media, tasks: BackgroundTasks
) -> Me:
    """Raw image body; the content-type guard already admitted only image/png|jpeg (SPEC §6).
    The type that counts is the one the bytes say (SPEC §4 *Static QR*)."""
    impersonation.forbid(me)
    raw = await _read_capped(request, qrimage.MAX_BYTES)
    user, old = await pay_methods.put_qr(db, media, me.user_id, raw)
    if old is not None:  # after the response, so after COMMIT (SPEC §4 Media storage)
        tasks.add_task(media.discard, [old])
    return _me_view(user, me, media)


@router.delete(
    "/me/pay-qr",
    tags=["me"],
    operation_id="deletePayQr",
    status_code=204,
    response_class=Response,
)
async def delete_pay_qr(
    me: CurrentUser, db: DbSession, media: Media, tasks: BackgroundTasks
) -> None:
    impersonation.forbid(me)
    old = await pay_methods.delete_qr(db, me.user_id)
    if old is not None:
        tasks.add_task(media.discard, [old])


# ---------------------------------------------------------------- invites
@router.get("/invites", tags=["invites"], operation_id="listInvites")
async def list_invites(me: CurrentUser, db: DbSession) -> list[Invite]:
    return [
        Invite(
            id=v.invite.id,
            status=v.status,
            placement=v.invite.placement,
            created_at=v.invite.created_at,
            expires_at=v.invite.expires_at,
            redeemed_by=None
            if v.redeemed_by is None
            else UserRef(
                id=v.redeemed_by[0], display_name=v.redeemed_by[1], active=v.redeemed_by[2]
            ),
            redeemed_at=v.invite.redeemed_at,
        )
        for v in await invites.list_for(db, me)
    ]


@router.post("/invites", tags=["invites"], operation_id="createInvite", status_code=201)
async def create_invite(
    body: InviteCreate, me: CurrentUser, db: DbSession, settings: AppSettings
) -> InviteCreated:
    invite, token = await invites.create(db, me, body.placement)
    return InviteCreated(
        invite=Invite(
            id=invite.id,
            status="pending",
            placement=invite.placement,
            created_at=invite.created_at,
            expires_at=invite.expires_at,
            redeemed_by=None,
            redeemed_at=None,
        ),
        token=token,
        url=f"{settings.public_base_url.rstrip('/')}/i/{token}",
    )


@router.delete(
    "/invites/{id}",
    tags=["invites"],
    operation_id="revokeInvite",
    status_code=204,
    response_class=Response,
)
async def revoke_invite(id: UUID, me: CurrentUser, db: DbSession) -> None:
    await invites.revoke(db, me, id)


@router.get("/invites/lookup/{token}", tags=["invites"], operation_id="lookupInvite")
async def lookup_invite(token: str, db: DbSession, response: Response) -> InvitePublic:
    response.headers["Cache-Control"] = "no-store"  # token in the URL (as for reset links)
    response.headers["Referrer-Policy"] = "no-referrer"
    invite, inviter = await invites.lookup(db, token)
    return InvitePublic(
        inviter=UserRef(id=inviter.id, display_name=inviter.display_name, active=True),
        expires_at=invite.expires_at,
    )


# ---------------------------------------------------------------- tree
@router.get("/tree", tags=["tree"], operation_id="getTree")
async def get_tree(me: CurrentUser, db: DbSession) -> list[TreeNode]:
    return [TreeNode.from_view(n) for n in await tree.tree_nodes(db, me)]


@router.patch("/users/{id}", tags=["tree"], operation_id="updateUser")
async def update_user(id: UUID, body: UserPatch, me: CurrentUser, db: DbSession) -> TreeNode:
    return TreeNode.from_view(await tree.set_can_invite(db, me, id, can_invite=body.can_invite))


@router.post(
    "/users/{id}/cut",
    tags=["tree"],
    operation_id="cutUser",
    status_code=204,
    response_class=Response,
)
async def cut_user(id: UUID, me: CurrentUser, db: DbSession) -> None:
    await tree.cut(db, me, id)


@router.post(
    "/users/{id}/uncut",
    tags=["tree"],
    operation_id="uncutUser",
    status_code=204,
    response_class=Response,
)
async def uncut_user(id: UUID, me: CurrentUser, db: DbSession) -> None:
    await tree.uncut(db, me, id)


@router.post(
    "/users/{id}/password-reset",
    tags=["tree"],
    operation_id="createPasswordReset",
    status_code=201,
)
async def create_password_reset(
    id: UUID, me: CurrentUser, db: DbSession, settings: AppSettings
) -> PasswordResetCreated:
    impersonation.forbid(me)
    row, token = await password_reset.create(db, me, id)
    return PasswordResetCreated(
        url=f"{settings.public_base_url.rstrip('/')}/r/{token}", expires_at=row.expires_at
    )


@router.post("/users/{id}/impersonate", tags=["tree"], operation_id="impersonateUser")
async def impersonate_user(
    id: UUID,
    me: CurrentUser,
    db: DbSession,
    response: Response,
    own_token: Annotated[str, Cookie(alias=SESSION_COOKIE)],
    media: Media,
) -> Me:
    started = await impersonation.start(db, me, id)
    actor = await _me(db, me)
    set_session_cookie(
        response, own_token, name=IMPERSONATOR_COOKIE, max_age=started.actor_seconds_left
    )
    set_session_cookie(response, started.token, max_age=int(impersonation.TTL.total_seconds()))
    return _me_of(
        started.target, media, UserRef(id=actor.id, display_name=actor.display_name, active=True)
    )


@router.post(
    "/auth/impersonation/end", tags=["auth"], operation_id="endImpersonation", response_model=Me
)
async def end_impersonation(
    db: DbSession,
    media: Media,
    actor_token: Annotated[str | None, Cookie(alias=IMPERSONATOR_COOKIE)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> Me | Response:
    """Returned (not raised) 401 so the ending commits and both cookies are cleared."""
    if not actor_token:
        raise ApiError(409, "not_impersonating")
    actor = await impersonation.end(db, actor_token, session_token)
    if actor == "foreign":
        stale = problem_response(409, "not_impersonating")
        clear_impersonator_cookie(stale)
        return stale
    if actor == "gone":
        gone = problem_response(401, "unauthenticated")
        clear_session_cookie(gone)
        clear_impersonator_cookie(gone)
        return gone
    user = await _me(db, actor)
    resp = Response(content=_me_of(user, media).model_dump_json(), media_type="application/json")
    set_session_cookie(resp, actor_token)
    clear_impersonator_cookie(resp)
    return resp


@router.get("/me/impersonations", tags=["me"], operation_id="listMyImpersonations")
async def list_my_impersonations(me: CurrentUser, db: DbSession) -> list[Impersonation]:
    return [
        Impersonation(
            actor=UserRef(id=r.actor_id, display_name=r.actor_name, active=r.actor_active),
            started_at=r.started_at,
            expires_at=r.expires_at,
            ended_at=r.ended_at,
        )
        for r in await impersonation.of_target(db, me.user_id)
    ]


# ---------------------------------------------------------------- users directory
@router.get("/users", tags=["users"], operation_id="listUsers")
async def list_users(me: CurrentUser, db: DbSession) -> list[UserRef]:
    rows = await db.execute(
        select(User.id, User.display_name)
        .where(active_clause(User), isolation.users_in(me))
        .order_by(User.display_name.collate(VI_COLLATION), User.id)
    )
    return [UserRef(id=uid, display_name=name, active=True) for uid, name in rows]
