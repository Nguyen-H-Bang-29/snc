"""Auth, me, tree, invites (openapi.yaml tags: auth, me, tree, users, invites)."""

from __future__ import annotations

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import EmailStr, Field, model_validator

from snc.models import InvitePlacement
from snc.schemas.common import DisplayName, RequestModel, ResponseModel, Timestamp, UserRef
from snc.tree import NodeView

Email = Annotated[EmailStr, Field(max_length=254)]


# ---------------------------------------------------------------- auth
class OtpRequest(RequestModel):
    email: Email
    invite_token: str | None = None


class OtpVerify(RequestModel):
    email: Email
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    invite_token: str | None = None


# ---------------------------------------------------------------- me
class BankAccount(RequestModel):
    bin: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    account_no: Annotated[str, Field(pattern=r"^[0-9A-Za-z]{1,19}$")]
    account_name: Annotated[str, Field(min_length=1, max_length=50)]


class Me(ResponseModel):
    id: UUID
    display_name: str
    email: str
    is_root: bool
    can_invite: bool
    bank: BankAccount | None
    has_pay_qr: bool
    created_at: Timestamp


class LoginResult(ResponseModel):
    me: Me
    is_new: bool


class MePatch(RequestModel):
    """Absent ≠ null for ``bank``: check ``model_fields_set`` (null removes the account)."""

    display_name: DisplayName | None = None
    bank: BankAccount | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        if "display_name" in self.model_fields_set and self.display_name is None:
            raise ValueError("display_name cannot be null")
        return self


# ---------------------------------------------------------------- tree
class TreeNode(ResponseModel):
    """A node as seen by the caller: ``email`` only for root, ``can_manage`` per SPEC §4."""

    id: UUID
    display_name: str
    email: str | None
    parent_id: UUID | None
    invited_by: UserRef | None
    depth: Annotated[int, Field(ge=0)]
    can_invite: bool
    can_manage: bool
    revoked_at: Timestamp | None
    active: bool
    created_at: Timestamp

    @classmethod
    def from_view(cls, node: NodeView) -> TreeNode:
        u = node.user
        inv = node.invited_by
        return cls(
            id=u.id,
            display_name=u.display_name,
            email=u.email if node.email_visible else None,
            parent_id=u.parent_id,
            invited_by=None
            if inv is None
            else UserRef(id=inv.id, display_name=inv.display_name, active=inv.active),
            depth=node.depth,
            can_invite=u.can_invite,
            can_manage=node.can_manage,
            revoked_at=u.revoked_at,
            active=node.active,
            created_at=u.created_at,
        )


class UserPatch(RequestModel):
    can_invite: bool


# ---------------------------------------------------------------- invites
InviteStatus = Literal["pending", "redeemed", "expired", "revoked"]


class InviteCreate(RequestModel):
    placement: InvitePlacement = "child"


class InvitePublic(ResponseModel):
    inviter: UserRef
    expires_at: Timestamp


class Invite(ResponseModel):
    id: UUID
    status: InviteStatus
    placement: InvitePlacement
    created_at: Timestamp
    expires_at: Timestamp
    redeemed_by: UserRef | None
    redeemed_at: Timestamp | None


class InviteCreated(ResponseModel):
    invite: Invite
    token: str
    url: str
