import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.payments import service
from app.modules.payments.service import (
    CashMovementInput,
    ShiftClose,
    ShiftOpen,
    ShiftOutput,
)
from app.modules.platform.service import run_once

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Tills"])
SELL = Permission.SALES_CREATE


@router.get("/shifts")
def list_shifts(
    branch_id: uuid.UUID,
    ctx: Context = allowed(Permission.SHIFTS_MANAGE),
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> Page[ShiftOutput]:
    rows = service.list_shifts(ctx, branch_id=branch_id, cursor=cursor, limit=limit + 1)
    return Page.of(rows, limit)


@router.get("/devices/{device_id}/shift")
def read_current_shift(device_id: uuid.UUID, ctx: Context = allowed(SELL)) -> ShiftOutput | None:
    """The open shift of a till, or null when the till is closed."""
    return service.shift_output(ctx, device_id)


@router.post("/shifts", status_code=201)
def open_shift(data: ShiftOpen, ctx: Context = allowed(SELL)) -> ShiftOutput:
    return service.open_shift(ctx, data)


@router.post("/shifts/{shift_id}/close")
def close_shift(shift_id: uuid.UUID, data: ShiftClose, ctx: Context = allowed(SELL)) -> ShiftOutput:
    return service.close_shift(ctx, shift_id, data)


@router.post("/shifts/{shift_id}/cash", status_code=201)
def move_cash(
    shift_id: uuid.UUID,
    data: CashMovementInput,
    key: IdempotencyKey = None,
    ctx: Context = allowed(Permission.SHIFTS_MANAGE),
) -> ShiftOutput:
    return run_once(
        ctx,
        f"cash_movement:{shift_id}",
        key,
        data,
        ShiftOutput,
        lambda: service.move_cash(ctx, shift_id, data),
    )
