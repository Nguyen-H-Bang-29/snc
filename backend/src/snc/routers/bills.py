"""bills, balances, banks."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter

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
    ShareStatusPut,
    SplitPreview,
    VietQr,
)
from snc.schemas.common import Page

router = APIRouter()


@router.get("/bills", tags=["bills"], operation_id="listBills")
async def list_bills(
    me: CurrentUser,
    db: DbSession,
    status: Literal["open", "settled", "all"] = "open",
    mine: bool = True,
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


@router.get("/bills/{id}/shares/{debtor_id}/vietqr", tags=["bills"], operation_id="getShareVietQr")
async def get_share_vietqr(
    id: UUID,
    debtor_id: UUID,
    me: CurrentUser,
    db: DbSession,
) -> VietQr:
    not_implemented()


@router.get("/balances", tags=["bills"], operation_id="getBalances")
async def get_balances(me: CurrentUser, db: DbSession) -> Balances:
    not_implemented()


@router.get("/banks", tags=["reference"], operation_id="listBanks")
async def list_banks(me: CurrentUser) -> list[Bank]:
    not_implemented()
