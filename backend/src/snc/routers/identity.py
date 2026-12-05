"""auth, me, invites, tree, users."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from snc import tree
from snc.auth import CurrentUser
from snc.db import DbSession
from snc.routers._common import AppSettings, not_implemented
from snc.schemas.common import UserRef
from snc.schemas.identity import (
    Invite,
    InviteCreate,
    InviteCreated,
    InvitePublic,
    LoginResult,
    Me,
    MePatch,
    OtpRequest,
    OtpVerify,
    TreeNode,
    UserPatch,
)

router = APIRouter()


# ---------------------------------------------------------------- auth
@router.post(
    "/auth/otp/request",
    tags=["auth"],
    operation_id="requestOtp",
    status_code=204,
    response_class=Response,
)
async def request_otp(body: OtpRequest, db: DbSession) -> None:
    not_implemented()


@router.post("/auth/otp/verify", tags=["auth"], operation_id="verifyOtp")
async def verify_otp(body: OtpVerify, db: DbSession, response: Response) -> LoginResult:
    not_implemented()


@router.get(
    "/auth/google/start",
    tags=["auth"],
    operation_id="googleStart",
    status_code=302,
    response_class=RedirectResponse,
)
async def google_start(invite: str | None = None) -> RedirectResponse:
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
    state: str,
    code: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    not_implemented()


@router.post(
    "/auth/logout", tags=["auth"], operation_id="logout", status_code=204, response_class=Response
)
async def logout(me: CurrentUser, db: DbSession, response: Response) -> None:
    not_implemented()


# ---------------------------------------------------------------- me
@router.get("/me", tags=["me"], operation_id="getMe")
async def get_me(me: CurrentUser, db: DbSession) -> Me:
    not_implemented()


@router.patch("/me", tags=["me"], operation_id="updateMe")
async def update_me(body: MePatch, me: CurrentUser, db: DbSession) -> Me:
    not_implemented()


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
async def put_pay_qr(request: Request, me: CurrentUser, db: DbSession) -> Me:
    """Raw image body; the content-type guard already admitted only image/png|jpeg (SPEC §6)."""
    not_implemented()


@router.delete(
    "/me/pay-qr",
    tags=["me"],
    operation_id="deletePayQr",
    status_code=204,
    response_class=Response,
)
async def delete_pay_qr(me: CurrentUser, db: DbSession) -> None:
    not_implemented()


# ---------------------------------------------------------------- invites
@router.get("/invites", tags=["invites"], operation_id="listInvites")
async def list_invites(me: CurrentUser, db: DbSession) -> list[Invite]:
    not_implemented()


@router.post("/invites", tags=["invites"], operation_id="createInvite", status_code=201)
async def create_invite(
    body: InviteCreate, me: CurrentUser, db: DbSession, settings: AppSettings
) -> InviteCreated:
    invite, token = await tree.create_invite(db, me, body.placement)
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
    not_implemented()


@router.get("/invites/lookup/{token}", tags=["invites"], operation_id="lookupInvite")
async def lookup_invite(token: str, db: DbSession) -> InvitePublic:
    not_implemented()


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


@router.get("/users/{id}/pay-qr", tags=["users"], operation_id="getPayQr", response_class=Response)
async def get_pay_qr(id: UUID, me: CurrentUser, db: DbSession) -> Response:
    not_implemented()


# ---------------------------------------------------------------- users directory
@router.get("/users", tags=["users"], operation_id="listUsers")
async def list_users(me: CurrentUser, db: DbSession) -> list[UserRef]:
    not_implemented()
