import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.inventory import service
from app.modules.inventory.schemas import (
    AdjustmentCreate,
    AdjustmentOutput,
    BatchOutput,
    CountCreate,
    Decision,
    ImportRequest,
    ImportResult,
    MovementOutput,
    StockOutput,
    TransferCreate,
    TransferOutput,
    TransferReceive,
)
from app.modules.platform.service import run_once

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Stock"])
VIEW = Permission.STOCK_VIEW
ADJUST = Permission.STOCK_ADJUST
TRANSFER = Permission.STOCK_TRANSFER
Limit = Annotated[int, Query(ge=1, le=200)]


@router.get("/stock")
def list_stock(
    branch_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    search: Annotated[str | None, Query(max_length=100)] = None,
    low_only: bool = False,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[StockOutput]:
    rows = service.list_stock(
        ctx, branch_id, search=search, low_only=low_only, cursor=cursor, limit=limit + 1
    )
    return Page.of(rows, limit)


@router.get("/stock/batches")
def list_batches(
    branch_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    variant_id: uuid.UUID | None = None,
    expiring_within_days: Annotated[int | None, Query(ge=0, le=3650)] = None,
) -> list[BatchOutput]:
    """Batches with stock, earliest expiry first. At most 500."""
    return service.list_batches(
        ctx, branch_id, variant_id=variant_id, expiring_within_days=expiring_within_days
    )


@router.get("/stock/movements")
def list_movements(
    branch_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    variant_id: uuid.UUID | None = None,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[MovementOutput]:
    rows = service.list_movements(
        ctx, branch_id, variant_id=variant_id, cursor=cursor, limit=limit + 1
    )
    return Page.of(rows, limit)


@router.get("/stock/adjustments")
def list_adjustments(
    ctx: Context = allowed(VIEW),
    status: Literal["pending", "posted", "rejected"] | None = None,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[AdjustmentOutput]:
    rows = service.list_adjustments(ctx, status=status, cursor=cursor, limit=limit + 1)
    return Page.of(rows, limit)


@router.post("/stock/adjustments", status_code=201)
def create_adjustment(
    data: AdjustmentCreate, key: IdempotencyKey = None, ctx: Context = allowed(ADJUST)
) -> AdjustmentOutput:
    return run_once(
        ctx,
        "stock_adjustment",
        key,
        data,
        AdjustmentOutput,
        lambda: service.create_adjustment(ctx, data),
    )


@router.post("/stock/counts", status_code=201)
def create_count(
    data: CountCreate, key: IdempotencyKey = None, ctx: Context = allowed(ADJUST)
) -> AdjustmentOutput:
    return run_once(
        ctx, "stock_count", key, data, AdjustmentOutput, lambda: service.create_count(ctx, data)
    )


@router.post("/stock/adjustments/{adjustment_id}/decision")
def decide_adjustment(
    adjustment_id: uuid.UUID,
    data: Decision,
    ctx: Context = allowed(Permission.STOCK_APPROVE),
) -> AdjustmentOutput:
    return service.decide_adjustment(ctx, adjustment_id, data.approve)


@router.get("/stock/transfers")
def list_transfers(
    ctx: Context = allowed(VIEW), cursor: uuid.UUID | None = None, limit: Limit = 50
) -> Page[TransferOutput]:
    return Page.of(service.list_transfers(ctx, cursor=cursor, limit=limit + 1), limit)


@router.post("/stock/transfers", status_code=201)
def create_transfer(
    data: TransferCreate, key: IdempotencyKey = None, ctx: Context = allowed(TRANSFER)
) -> TransferOutput:
    return run_once(
        ctx, "stock_transfer", key, data, TransferOutput, lambda: service.create_transfer(ctx, data)
    )


@router.post("/stock/transfers/{transfer_id}/receive")
def receive_transfer(
    transfer_id: uuid.UUID, data: TransferReceive, ctx: Context = allowed(TRANSFER)
) -> TransferOutput:
    return service.receive_transfer(ctx, transfer_id, data)


@router.post("/stock/transfers/{transfer_id}/cancel")
def cancel_transfer(transfer_id: uuid.UUID, ctx: Context = allowed(TRANSFER)) -> TransferOutput:
    return service.cancel_transfer(ctx, transfer_id)


@router.post("/products/import", status_code=201)
def import_products(
    data: ImportRequest,
    key: IdempotencyKey = None,
    ctx: Context = allowed(Permission.PRODUCTS_MANAGE),
) -> ImportResult:
    return run_once(
        ctx, "product_import", key, data, ImportResult, lambda: service.import_products(ctx, data)
    )
