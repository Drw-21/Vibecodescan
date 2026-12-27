import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.accounting.schemas import StatementLine
from app.modules.customers import service
from app.modules.customers.schemas import (
    CustomerCreate,
    CustomerOutput,
    CustomerPaymentInput,
    CustomerPaymentOutput,
    CustomerUpdate,
)
from app.modules.platform.service import run_once

router = APIRouter(prefix="/organizations/{organization_id}/customers", tags=["Customers"])
VIEW = Permission.CUSTOMERS_VIEW
MANAGE = Permission.CUSTOMERS_MANAGE
Limit = Annotated[int, Query(ge=1, le=200)]


@router.get("")
def list_customers(
    ctx: Context = allowed(VIEW),
    search: Annotated[str | None, Query(max_length=100)] = None,
    owing_only: bool = False,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[CustomerOutput]:
    rows = service.list_customers(
        ctx, search=search, cursor=cursor, limit=limit + 1, owing_only=owing_only
    )
    return Page.of(rows, limit)


@router.post("", status_code=201)
def create_customer(
    data: CustomerCreate, key: IdempotencyKey = None, ctx: Context = allowed(MANAGE)
) -> CustomerOutput:
    return run_once(
        ctx, "customer", key, data, CustomerOutput, lambda: service.create_customer(ctx, data)
    )


@router.get("/{customer_id}")
def read_customer(customer_id: uuid.UUID, ctx: Context = allowed(VIEW)) -> CustomerOutput:
    return service.describe(ctx, [service.get_customer(ctx, customer_id)])[0]


@router.patch("/{customer_id}")
def update_customer(
    customer_id: uuid.UUID, data: CustomerUpdate, ctx: Context = allowed(MANAGE)
) -> CustomerOutput:
    return service.update_customer(ctx, customer_id, data)


@router.post("/{customer_id}/erase", status_code=204)
def erase_customer(
    customer_id: uuid.UUID, ctx: Context = allowed(Permission.CUSTOMERS_ERASE)
) -> None:
    service.erase_customer(ctx, customer_id)


@router.get("/{customer_id}/statement")
def read_statement(
    customer_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[StatementLine]:
    return Page.of(service.statement(ctx, customer_id, cursor=cursor, limit=limit + 1), limit)


@router.post("/{customer_id}/payments", status_code=201)
def take_payment(
    customer_id: uuid.UUID,
    data: CustomerPaymentInput,
    key: IdempotencyKey = None,
    ctx: Context = allowed(Permission.SALES_CREATE),
) -> CustomerPaymentOutput:
    return run_once(
        ctx,
        f"customer_payment:{customer_id}",
        key,
        data,
        CustomerPaymentOutput,
        lambda: service.take_payment(ctx, customer_id, data),
    )
