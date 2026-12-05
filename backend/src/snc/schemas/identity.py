"""Auth, me, tree, invites (openapi.yaml tags: auth, me, tree, users, invites)."""

from __future__ import annotations

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import EmailStr, Field, model_validator

from snc.schemas.common import DisplayName, RequestModel, ResponseModel, Timestamp, UserRef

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
    id: UUID
    display_name: str
    email: str
    inviter_id: UUID | None
    depth: Annotated[int, Field(ge=0)]
    can_invite: bool
    revoked_at: Timestamp | None
    active: bool
    created_at: Timestamp


class UserPatch(RequestModel):
    can_invite: bool


# ---------------------------------------------------------------- invites
InviteStatus = Literal["pending", "redeemed", "expired", "revoked"]


class InvitePublic(ResponseModel):
    inviter: UserRef
    expires_at: Timestamp


class Invite(ResponseModel):
    id: UUID
    status: InviteStatus
    created_at: Timestamp
    expires_at: Timestamp
    redeemed_by: UserRef | None
    redeemed_at: Timestamp | None


class InviteCreated(ResponseModel):
    invite: Invite
    token: str
    url: str
