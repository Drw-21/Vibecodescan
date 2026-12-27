import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.accounting import service
from app.modules.accounting.schemas import (
    AccountCreate,
    AccountOutput,
    AccountUpdate,
    JournalEntryOutput,
    LockInput,
    LockOutput,
    ManualEntry,
    ReversalInput,
)
from app.modules.platform.service import run_once

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Accounting"])
VIEW = Permission.ACCOUNTING_VIEW
POST = Permission.ACCOUNTING_POST


@router.get("/accounts")
def list_accounts(ctx: Context = allowed(VIEW)) -> list[AccountOutput]:
    return service.account_outputs(ctx)


@router.post("/accounts", status_code=201)
def create_account(data: AccountCreate, ctx: Context = allowed(POST)) -> AccountOutput:
    return AccountOutput.model_validate(service.create_account(ctx, data))


@router.patch("/accounts/{account_id}")
def update_account(
    account_id: uuid.UUID, data: AccountUpdate, ctx: Context = allowed(POST)
) -> AccountOutput:
    return AccountOutput.model_validate(service.update_account(ctx, account_id, data))


@router.get("/journal")
def list_journal(
    ctx: Context = allowed(VIEW),
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: uuid.UUID | None = None,
    since: date | None = None,
    until: date | None = None,
    account_id: uuid.UUID | None = None,
) -> Page[JournalEntryOutput]:
    rows = service.list_entries(
        ctx, limit=limit + 1, cursor=cursor, since=since, until=until, account_id=account_id
    )
    return Page.of(rows, limit)


@router.post("/journal", status_code=201)
def post_journal(
    data: ManualEntry, key: IdempotencyKey = None, ctx: Context = allowed(POST)
) -> JournalEntryOutput:
    return run_once(
        ctx, "journal", key, data, JournalEntryOutput, lambda: service.post_manual(ctx, data)
    )


@router.post("/journal/{entry_id}/reverse", status_code=201)
def reverse_journal(
    entry_id: uuid.UUID, data: ReversalInput, ctx: Context = allowed(POST)
) -> JournalEntryOutput:
    return service.reverse_entry(ctx, entry_id, data.reason)


@router.get("/accounting-lock")
def read_lock(ctx: Context = allowed(VIEW)) -> LockOutput:
    return LockOutput(closed_through=service.closed_through(ctx))


@router.put("/accounting-lock")
def set_lock(data: LockInput, ctx: Context = allowed(Permission.ACCOUNTING_CLOSE)) -> LockOutput:
    return LockOutput(closed_through=service.set_lock(ctx, data))
