import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.sync import service
from app.modules.sync.schemas import (
    IssueOutput,
    IssueSettle,
    OfflineItems,
    OfflineSaleInput,
    OfflineSaleResult,
)

router = APIRouter(prefix="/organizations/{organization_id}/sync", tags=["Offline selling"])
SELL = Permission.SALES_CREATE
SETTLE = Permission.SALES_OVERRIDE


@router.get("/items")
def read_items(
    branch_id: uuid.UUID,
    since: AwareDatetime | None = None,
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
    ctx: Context = allowed(SELL),
) -> OfflineItems:
    return service.list_items(ctx, branch_id, since, cursor, limit)


@router.post("/sales", status_code=201)
def accept_sale(
    data: OfflineSaleInput, key: IdempotencyKey = None, ctx: Context = allowed(SELL)
) -> OfflineSaleResult:
    return service.accept_sale(ctx, key, data)


@router.get("/issues")
def list_issues(
    branch_id: uuid.UUID,
    status: Literal["open", "settled"] = "open",
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ctx: Context = allowed(SETTLE),
) -> Page[IssueOutput]:
    return Page.of(service.list_issues(ctx, branch_id, status, cursor, limit + 1), limit)


@router.post("/issues/{issue_id}/settle")
def settle_issue(
    issue_id: uuid.UUID, data: IssueSettle, ctx: Context = allowed(SETTLE)
) -> IssueOutput:
    return service.settle_issue(ctx, issue_id, data)
