import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import AnyMember, IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.platform.service import run_once
from app.modules.sales import service
from app.modules.sales.schemas import (
    ReturnCreate,
    ReturnOutput,
    SaleCreate,
    SaleOutput,
    SaleSummary,
    TillItem,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Sales"])
SELL = Permission.SALES_CREATE


@router.get("/till/items")
def list_till_items(
    branch_id: uuid.UUID,
    ctx: Context = allowed(SELL),
    search: Annotated[str | None, Query(max_length=100)] = None,
    category_id: uuid.UUID | None = None,
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
) -> Page[TillItem]:
    """What can be sold, with prices, tax and stock. A search returns one page only."""
    rows = service.list_till_items(
        ctx, branch_id, search=search, category_id=category_id, cursor=cursor, limit=limit + 1
    )
    page = Page[TillItem].of(rows, limit)
    return page.model_copy(update={"next_cursor": None}) if search else page


@router.get("/sales")
def list_sales(
    branch_id: uuid.UUID,
    ctx: AnyMember,
    number: Annotated[str | None, Query(max_length=40)] = None,
    customer_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[SaleSummary]:
    """Newest first. People who may not view all sales get only their own."""
    rows = service.list_sales(
        ctx,
        branch_id,
        number=number,
        customer_id=customer_id,
        since=since,
        until=until,
        cursor=cursor,
        limit=limit + 1,
    )
    return Page.of(rows, limit)


@router.post("/sales", status_code=201)
def create_sale(
    data: SaleCreate, key: IdempotencyKey = None, ctx: Context = allowed(SELL)
) -> SaleOutput:
    return run_once(ctx, "sale", key, data, SaleOutput, lambda: service.create_sale(ctx, data))


@router.get("/sales/{sale_id}")
def read_sale(sale_id: uuid.UUID, ctx: AnyMember) -> SaleOutput:
    return service.get_sale(ctx, sale_id)


@router.get("/sales/{sale_id}/returns")
def list_returns(sale_id: uuid.UUID, ctx: AnyMember) -> list[ReturnOutput]:
    return service.list_returns(ctx, sale_id)


@router.post("/sales/{sale_id}/returns", status_code=201)
def create_return(
    sale_id: uuid.UUID,
    data: ReturnCreate,
    key: IdempotencyKey = None,
    ctx: Context = allowed(SELL),
) -> ReturnOutput:
    return run_once(
        ctx,
        f"sale_return:{sale_id}",
        key,
        data,
        ReturnOutput,
        lambda: service.create_return(ctx, sale_id, data),
    )
