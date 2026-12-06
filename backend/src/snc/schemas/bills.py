"""Bills, shares, balances, share payment (VietQR / static QR), banks.

openapi.yaml tags: bills, reference.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from snc.schemas.common import RequestModel, ResponseModel, Timestamp, UserRef, Vnd, WireUuid

SplitMode = Literal["equal", "exact"]
ShareStatus = Literal["unpaid", "paid"]
BillState = Literal["open", "settled", "voided"]
BillLogKind = Literal["created", "edited", "voided", "share_paid", "share_unpaid"]


class Participant(RequestModel):
    user_id: WireUuid
    units: Annotated[int, Field(ge=1, le=100)] = 1
    amount_vnd: Vnd | None = None


class BillDraft(RequestModel):
    """The caller is always the creditor (SPEC v0.6). Shape-level rules only. DB-dependent
    rules (active users, event exists) live in the service; both surface as 422
    validation_failed (SPEC §6)."""

    title: Annotated[str, Field(min_length=1, max_length=100)]
    total_vnd: Annotated[Vnd, Field(ge=1)]
    event_id: WireUuid | None = None
    split: SplitMode
    participants: Annotated[list[Participant], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def _check(self) -> Self:
        ids = [p.user_id for p in self.participants]
        if len(set(ids)) != len(ids):
            raise ValueError("participants must be unique")
        if self.split == "exact":
            amounts = [p.amount_vnd for p in self.participants]
            if any(a is None for a in amounts):
                raise ValueError("exact split requires amount_vnd on every participant")
            if sum(a for a in amounts if a is not None) != self.total_vnd:
                raise ValueError("exact amounts must sum to total_vnd")
        return self


class PreviewShare(ResponseModel):
    user_id: UUID
    units: Annotated[int, Field(ge=1)]
    amount_vnd: Vnd
    is_creditor: bool


class SplitPreview(ResponseModel):
    shares: list[PreviewShare]
    creditor_residue_vnd: Vnd


class Share(ResponseModel):
    debtor: UserRef
    units: Annotated[int, Field(ge=1)]
    amount_vnd: Vnd
    status: ShareStatus
    status_set_by: UserRef | None
    status_set_at: Timestamp | None
    is_creditor: bool


class BillLogEntry(ResponseModel):
    id: int
    at: Timestamp
    actor: UserRef
    kind: BillLogKind
    debtor: UserRef | None
    payload: dict[str, Any]  # Any: free-form JSON per kind (see openapi BillLogEntry.payload)


class BillEventRef(ResponseModel):
    id: UUID
    title: str
    starts_at: Timestamp


class BillSummary(ResponseModel):
    id: UUID
    no: Annotated[int, Field(ge=1)]
    title: str
    total_vnd: Vnd
    creditor: UserRef
    state: BillState
    paid_count: Annotated[int, Field(ge=0)]
    share_count: Annotated[int, Field(ge=0)]
    my_share: Share | None
    created_at: Timestamp


class Bill(BillSummary):
    split: SplitMode
    event: BillEventRef | None
    creditor_residue_vnd: Vnd
    voided_at: Timestamp | None
    editable: bool
    shares: list[Share]
    log: list[BillLogEntry]


class BillVoid(RequestModel):
    reason: Annotated[str, Field(max_length=200)] | None = None


class ShareStatusPut(RequestModel):
    status: ShareStatus


class Bank(ResponseModel):
    bin: Annotated[str, Field(pattern=r"^[0-9]{6}$")]
    code: str
    short_name: str
    name: str


class VietQr(ResponseModel):
    """EMVCo MPM payload with amount, memo and CRC; amount and memo live on ``SharePayment``."""

    payload: str
    bank: Bank
    account_no: str
    account_name: str


PaymentMethod = Literal["vietqr", "image"]


class SharePayment(ResponseModel):
    """How to pay one share (SPEC §4 payment method resolution: bank account wins over image)."""

    method: PaymentMethod
    amount_vnd: Vnd
    memo: Annotated[str, Field(max_length=25)]
    vietqr: VietQr | None
    image_url: str | None

    @model_validator(mode="after")
    def _one_method(self) -> Self:
        if (self.method == "vietqr") != (self.vietqr is not None):
            raise ValueError("vietqr is set iff method = vietqr")
        if (self.method == "image") != (self.image_url is not None):
            raise ValueError("image_url is set iff method = image")
        return self


class OpenShare(ResponseModel):
    bill_id: UUID
    bill_no: int
    title: str
    counterparty: UserRef
    amount_vnd: Vnd
    created_at: Timestamp


class Balances(ResponseModel):
    owe_vnd: Vnd
    owed_vnd: Vnd
    owe: list[OpenShare]
    owed: list[OpenShare]
