"""bills, balances, banks."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query, Response

from snc import balances, banks, bill_views, bills, isolation, reminders
from snc.auth import CurrentUser
from snc.db import DbSession
from snc.mail.deps import Mailer
from snc.media import Media
from snc.reminders import ReminderBudget
from snc.routers._common import AppSettings, Cursor, Limit
from snc.schemas.bills import (
    Balances,
    Bank,
    Bill,
    BillDraft,
    BillSummary,
    BillVoid,
    OpenShare,
    PreviewShare,
    SharePayment,
    ShareStatusPut,
    SplitPreview,
    VietQr,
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
    items, next_cursor = await bill_views.list_page(
        db, me, include_settled=include_settled, cursor=cursor, limit=limit
    )
    return Page[BillSummary](items=items, next_cursor=next_cursor)


@router.post("/bills", tags=["bills"], operation_id="createBill", status_code=201)
async def create_bill(
    body: BillDraft,
    me: CurrentUser,
    db: DbSession,
    response: Response,
    settings: AppSettings,
    mailer: Mailer,
    budget: ReminderBudget,
    background: BackgroundTasks,
    remind: Annotated[bool, Query()] = False,
) -> Bill:
    created = await bills.create(db, me, body, reminders=budget if remind else None)
    bill = created.bill
    if created.remind:
        # Background tasks run after the response, and DbSession commits before it
        # (scope="function"), so the bill exists before its mail can arrive.
        emails = await reminders.compose(
            db, bill, created.remind, base_url=settings.public_base_url
        )
        background.add_task(reminders.deliver, emails, mailer)
    response.headers["Location"] = f"/api/bills/{bill.id}"
    return await bill_views.view(db, bill, me.user_id)


# Declared before /bills/{id} so "preview" is never parsed as an id (it would 422 anyway).
@router.post("/bills/preview", tags=["bills"], operation_id="previewBill")
async def preview_bill(body: BillDraft, me: CurrentUser, db: DbSession) -> SplitPreview:
    plan = await bills.preview(db, me, body)
    return SplitPreview(
        shares=[
            PreviewShare(
                user_id=c.user_id, units=c.units, amount_vnd=c.amount_vnd, is_creditor=c.is_creditor
            )
            for c in plan.shares
        ],
        creditor_residue_vnd=plan.residue,
    )


@router.get("/bills/{id}", tags=["bills"], operation_id="getBill")
async def get_bill(id: UUID, me: CurrentUser, db: DbSession) -> Bill:
    return await bill_views.view(db, await isolation.bill(db, me, id), me.user_id)


@router.put("/bills/{id}", tags=["bills"], operation_id="replaceBill")
async def replace_bill(
    id: UUID,
    body: BillDraft,
    me: CurrentUser,
    db: DbSession,
) -> Bill:
    return await bill_views.view(db, await bills.replace(db, me, id, body), me.user_id)


@router.post("/bills/{id}/void", tags=["bills"], operation_id="voidBill")
async def void_bill(
    id: UUID,
    body: BillVoid,
    me: CurrentUser,
    db: DbSession,
) -> Bill:
    return await bill_views.view(db, await bills.void(db, me, id, body), me.user_id)


@router.put("/bills/{id}/shares/{debtor_id}/status", tags=["bills"], operation_id="setShareStatus")
async def set_share_status(
    id: UUID,
    debtor_id: UUID,
    body: ShareStatusPut,
    me: CurrentUser,
    db: DbSession,
) -> Bill:
    bill = await bills.set_status(db, me, id, debtor_id, body.status)
    return await bill_views.view(db, bill, me.user_id)


@router.get(
    "/bills/{id}/shares/{debtor_id}/payment", tags=["bills"], operation_id="getSharePayment"
)
async def get_share_payment(
    id: UUID,
    debtor_id: UUID,
    me: CurrentUser,
    db: DbSession,
    media: Media,
) -> SharePayment:
    p = await bills.payment(db, me, id, debtor_id)
    qr = None
    if p.bank is not None and p.payload is not None:
        qr = VietQr(
            payload=p.payload,
            bank=Bank(
                bin=p.bank.bin, code=p.bank.code, short_name=p.bank.short_name, name=p.bank.name
            ),
            account_no=p.creditor.bank_account_no or "",
            account_name=p.creditor.bank_account_name or "",
        )
    return SharePayment(
        method="vietqr" if qr else "image",
        amount_vnd=p.amount_vnd,
        memo=p.memo,
        vietqr=qr,
        image_url=None if qr else media.url(p.creditor.pay_qr_key),
    )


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
