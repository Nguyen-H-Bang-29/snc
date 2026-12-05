"""auth, me, invites, tree, users."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from fastapi.responses import RedirectResponse, Response

from snc.auth import CurrentUser, RootUser
from snc.db import DbSession
from snc.routers._common import not_implemented
from snc.schemas.common import EmptyBody, UserRef
from snc.schemas.identity import (
    Invite,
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


# ---------------------------------------------------------------- invites
@router.get("/invites", tags=["invites"], operation_id="listInvites")
async def list_invites(me: CurrentUser, db: DbSession) -> list[Invite]:
    not_implemented()


@router.post("/invites", tags=["invites"], operation_id="createInvite", status_code=201)
async def create_invite(body: EmptyBody, me: CurrentUser, db: DbSession) -> InviteCreated:
    not_implemented()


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


# ---------------------------------------------------------------- tree (root only)
@router.get("/tree", tags=["tree"], operation_id="getTree")
async def get_tree(root: RootUser, db: DbSession) -> list[TreeNode]:
    not_implemented()


@router.patch("/users/{id}", tags=["tree"], operation_id="updateUserByRoot")
async def update_user_by_root(
    id: UUID,
    body: UserPatch,
    root: RootUser,
    db: DbSession,
) -> TreeNode:
    not_implemented()


@router.post(
    "/users/{id}/cut",
    tags=["tree"],
    operation_id="cutUser",
    status_code=204,
    response_class=Response,
)
async def cut_user(id: UUID, root: RootUser, db: DbSession) -> None:
    not_implemented()


@router.post(
    "/users/{id}/uncut",
    tags=["tree"],
    operation_id="uncutUser",
    status_code=204,
    response_class=Response,
)
async def uncut_user(id: UUID, root: RootUser, db: DbSession) -> None:
    not_implemented()


# ---------------------------------------------------------------- users directory
@router.get("/users", tags=["users"], operation_id="listUsers")
async def list_users(me: CurrentUser, db: DbSession) -> list[UserRef]:
    not_implemented()
