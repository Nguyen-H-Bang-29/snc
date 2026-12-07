"""Auth, me, tree, invites (openapi.yaml tags: auth, me, tree, users, invites)."""

from __future__ import annotations

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from snc import banks, passwords
from snc.models import InvitePlacement, User
from snc.schemas.common import DisplayName, RequestModel, ResponseModel, Timestamp, UserRef
from snc.textfold import ascii_upper
from snc.tree import NodeView

Email = Annotated[EmailStr, Field(max_length=254)]

# Passwords opt out of RequestModel's whitespace stripping: spaces are part of the secret.
AnyPassword = Annotated[
    str, StringConstraints(strip_whitespace=False, max_length=passwords.MAX_LENGTH)
]
"""A password being checked (login, current password): only bounded, never policy-checked."""
NewPassword = Annotated[
    str,
    # Raw cap only (bounds work before normalising); the policy runs on the NFKC form.
    StringConstraints(strip_whitespace=False, max_length=4 * passwords.MAX_LENGTH),
    AfterValidator(passwords.check_new_password),
]
"""A password being set: SPEC §4 policy (NIST SP 800-63B), no composition rules."""


# ---------------------------------------------------------------- auth
class OtpRequest(RequestModel):
    email: Email
    invite_token: str | None = None


class OtpVerify(RequestModel):
    email: Email
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    invite_token: str | None = None


class PasswordLogin(RequestModel):
    email: Email
    password: AnyPassword


class PasswordSignup(RequestModel):
    email: Email
    password: NewPassword
    invite_token: str


class PasswordResetRedeem(RequestModel):
    token: str
    new_password: NewPassword


class PasswordResetInfo(ResponseModel):
    display_name: str
    created_by: str
    expires_at: Timestamp


class PasswordResetCreated(ResponseModel):
    url: str
    expires_at: Timestamp


# ---------------------------------------------------------------- me
class PasswordSet(RequestModel):
    current_password: AnyPassword | None = None
    new_password: NewPassword


class BankAccount(RequestModel):
    bin: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    account_no: Annotated[str, Field(pattern=r"^[0-9A-Za-z]{1,19}$")]
    account_name: Annotated[str, Field(min_length=1, max_length=50)]


class Me(ResponseModel):
    id: UUID
    display_name: str
    email: str
    email_verified: bool
    has_password: bool
    is_root: bool
    can_invite: bool
    bank: BankAccount | None
    pay_qr_url: str | None
    created_at: Timestamp
    impersonated_by: UserRef | None

    @classmethod
    def from_user(
        cls, u: User, *, pay_qr_url: str | None, impersonated_by: UserRef | None = None
    ) -> Me:
        """``pay_qr_url`` = ``MediaStore.url(u.pay_qr_key)``; the schema doesn't know the origin."""
        bank = (
            None
            if u.bank_bin is None or u.bank_account_no is None or u.bank_account_name is None
            else BankAccount(
                bin=u.bank_bin, account_no=u.bank_account_no, account_name=u.bank_account_name
            )
        )
        return cls(
            id=u.id,
            display_name=u.display_name,
            email=u.email,
            email_verified=u.email_verified_at is not None,
            has_password=u.password_hash is not None,
            is_root=u.parent_id is None,
            can_invite=u.can_invite,
            bank=bank,
            pay_qr_url=pay_qr_url,
            created_at=u.created_at,
            impersonated_by=impersonated_by,
        )


class LoginResult(ResponseModel):
    me: Me
    is_new: bool


class MePatch(RequestModel):
    """Absent ≠ null for ``bank``: check ``model_fields_set`` (null removes the account)."""

    display_name: DisplayName | None = None
    bank: BankAccount | None = None

    @field_validator("bank")
    @classmethod
    def _known_bank(cls, bank: BankAccount | None) -> BankAccount | None:
        """BIN must be in the /banks snapshot; the name is stored as banks print it (A7)."""
        if bank is None:
            return None
        if bank.bin not in banks.by_bin():
            raise ValueError("bin is not in the bank list (GET /banks)")
        name = ascii_upper(bank.account_name)
        if not name:
            raise ValueError("account_name has no letters or digits")
        return bank.model_copy(update={"account_name": name})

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
InviteStatus = Literal["active", "expired", "revoked"]


class InviteCreate(RequestModel):
    placement: InvitePlacement = "child"


class InvitePublic(ResponseModel):
    inviter: UserRef
    expires_at: Timestamp


class InviteJoin(ResponseModel):
    user: UserRef
    joined_at: Timestamp


class Invite(ResponseModel):
    """``joined``: everyone who joined through the link, oldest first (SPEC v0.23 §4 Invites)."""

    id: UUID
    status: InviteStatus
    placement: InvitePlacement
    created_at: Timestamp
    expires_at: Timestamp
    joined: list[InviteJoin]


class InviteCreated(ResponseModel):
    invite: Invite
    token: str
    url: str


class Impersonation(ResponseModel):
    actor: UserRef
    started_at: Timestamp
    expires_at: Timestamp
    ended_at: Timestamp | None
