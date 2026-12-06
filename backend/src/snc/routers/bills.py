"""bills, balances, banks."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Response

from snc import balances, banks
from snc.auth import CurrentUser
from snc.db import DbSession
from snc.routers._common import Cursor, Limit, not_implemented
from snc.schemas.bills import (
    Balances,
    Bank,
    Bill,
    BillDraft,
    BillSummary,
    BillVoid,
    OpenShare,
    SharePayment,
    ShareStatusPut,
    SplitPreview,
)
from snc.schemas.common import Page, UserRef

router = APIRouter()


@router.get("/bills", tags=["bills"], operation_id="listBills")
async def list_bills(
    me: CurrentUser,
    db: DbSession,
    include_settled: bool = False,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> Page[BillSummary]:
    not_implemented()


@router.post("/bills", tags=["bills"], operation_id="createBill", status_code=201)
async def create_bill(body: BillDraft, me: CurrentUser, db: DbSession) -> Bill:
    not_implemented()


# Declared before /bills/{id} so "preview" is never parsed as an id (it would 422 anyway).
@router.post("/bills/preview", tags=["bills"], operation_id="previewBill")
async def preview_bill(body: BillDraft, me: CurrentUser, db: DbSession) -> SplitPreview:
    not_implemented()


@router.get("/bills/{id}", tags=["bills"], operation_id="getBill")
async def get_bill(id: UUID, me: CurrentUser, db: DbSession) -> Bill:
    not_implemented()


@router.put("/bills/{id}", tags=["bills"], operation_id="replaceBill")
async def replace_bill(
    id: UUID,
    body: BillDraft,
    me: CurrentUser,
    db: DbSession,
) -> Bill:
    not_implemented()


@router.post("/bills/{id}/void", tags=["bills"], operation_id="voidBill")
async def void_bill(
    id: UUID,
    body: BillVoid,
    me: CurrentUser,
    db: DbSession,
) -> Bill:
    not_implemented()


@router.put("/bills/{id}/shares/{debtor_id}/status", tags=["bills"], operation_id="setShareStatus")
async def set_share_status(
    id: UUID,
    debtor_id: UUID,
    body: ShareStatusPut,
    me: CurrentUser,
    db: DbSession,
) -> Bill:
    not_implemented()


@router.get(
    "/bills/{id}/shares/{debtor_id}/payment", tags=["bills"], operation_id="getSharePayment"
)
async def get_share_payment(
    id: UUID,
    debtor_id: UUID,
    me: CurrentUser,
    db: DbSession,
) -> SharePayment:
    not_implemented()


@router.get("/balances", tags=["bills"], operation_id="getBalances")
async def get_balances(me: CurrentUser, db: DbSession) -> Balances:
    owe, owed = await balances.for_user(db, me.user_id)

    def share(o: balances.Open) -> OpenShare:
        return OpenShare(
            bill_id=o.bill_id,
            bill_no=o.bill_no,
            title=o.title,
            counterparty=UserRef(
                id=o.counterparty_id,
                display_name=o.counterparty_name,
                active=o.counterparty_active,
            ),
            amount_vnd=o.amount_vnd,
            created_at=o.created_at,
        )

    return Balances(
        owe_vnd=sum(o.amount_vnd for o in owe),
        owed_vnd=sum(o.amount_vnd for o in owed),
        owe=[share(o) for o in owe],
        owed=[share(o) for o in owed],
    )


@router.get("/banks", tags=["reference"], operation_id="listBanks")
async def list_banks(me: CurrentUser, response: Response) -> list[Bank]:
    # Static per deploy; private because the route needs a session.
    response.headers["Cache-Control"] = "private, max-age=86400"
    return [
        Bank(bin=b.bin, code=b.code, short_name=b.short_name, name=b.name)
        for b in banks.all_banks()
    ]
