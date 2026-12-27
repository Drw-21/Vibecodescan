"""Tills, shifts and the money that passes through them."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field
from sqlalchemy import func, select

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.money import ZERO, NonNegativeMoney, PositiveMoney
from app.core.permissions import Permission
from app.core.schemas import Input, Output
from app.modules.accounting import chart
from app.modules.accounting import service as accounting
from app.modules.accounting.service import Line, credit, debit
from app.modules.audit.service import record
from app.modules.organizations.service import get_device
from app.modules.payments.models import CashMovement, Payment, Shift
from app.modules.platform.service import next_number

Method = Literal["cash", "mtn_momo", "airtel_money", "card", "bank", "credit", "loyalty"]
# Money that really arrives. Credit is a promise, and points are a discount.
MONEY_METHODS = {"cash", "mtn_momo", "airtel_money", "card", "bank"}
MoneyMethod = Literal["cash", "mtn_momo", "airtel_money", "card", "bank"]
METHOD_ACCOUNTS: dict[str, str] = {
    "cash": chart.CASH,
    "mtn_momo": chart.MOBILE_MONEY_MTN,
    "airtel_money": chart.MOBILE_MONEY_AIRTEL,
    "card": chart.CARD_CLEARING,
    "bank": chart.BANK,
    "credit": chart.RECEIVABLE,
    "loyalty": chart.LOYALTY_EXPENSE,
}


class PaymentInput(Input):
    method: Method
    amount: PositiveMoney
    # The provider's transaction ID, copied by the cashier. It is not checked with the provider.
    reference: str | None = Field(default=None, max_length=100)


class PaymentOutput(Output):
    id: uuid.UUID
    method: str
    amount: Decimal
    reference: str | None
    is_verified: bool


class ShiftOpen(Input):
    device_id: uuid.UUID
    opening_float: NonNegativeMoney


class ShiftClose(Input):
    counted_cash: NonNegativeMoney
    note: str | None = Field(default=None, max_length=500)


class CashMovementInput(Input):
    kind: Literal["to_bank", "from_bank", "to_owner"]
    amount: PositiveMoney
    note: Annotated[str | None, Field(max_length=500)] = None


class MethodTotal(Output):
    method: str
    amount: Decimal


class ShiftOutput(Output):
    id: uuid.UUID
    branch_id: uuid.UUID
    device_id: uuid.UUID
    opened_by: uuid.UUID | None
    opened_at: datetime
    opening_float: Decimal
    closed_at: datetime | None
    # Hidden while the till is open, so the cashier counts honestly.
    expected_cash: Decimal | None
    counted_cash: Decimal | None
    difference: Decimal | None
    note: str | None
    totals: list[MethodTotal]


@dataclass(frozen=True)
class Tender:
    method: str
    amount: Decimal
    reference: str | None = None


def record_payments(
    ctx: Context,
    tenders: Iterable[Tender],
    *,
    source_type: str,
    source_id: uuid.UUID,
    branch_id: uuid.UUID,
    shift_id: uuid.UUID | None,
    occurred_at: datetime,
) -> list[Payment]:
    payments = [
        Payment(
            id=new_id(),
            organization_id=ctx.organization_id,
            branch_id=branch_id,
            shift_id=shift_id,
            source_type=source_type,
            source_id=source_id,
            method=tender.method,
            amount=tender.amount,
            reference=tender.reference,
            occurred_at=occurred_at,
            created_by=ctx.user_id,
            is_verified=False,
        )
        for tender in tenders
        if tender.amount
    ]
    ctx.db.add_all(payments)
    ctx.db.flush()
    return payments


def payment_lines(tenders: Iterable[Tender], customer_id: uuid.UUID | None) -> list[Line]:
    """The accounting side of payments: money in is a debit, and money out a credit."""
    return [
        debit(
            METHOD_ACCOUNTS[tender.method],
            tender.amount,
            customer_id=customer_id if tender.method == "credit" else None,
        )
        for tender in tenders
    ]


def payments_for(
    ctx: Context, source_type: str, source_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[PaymentOutput]]:
    ids = list(source_ids)
    found: dict[uuid.UUID, list[PaymentOutput]] = {item: [] for item in ids}
    rows = ctx.db.scalars(
        select(Payment)
        .where(
            Payment.organization_id == ctx.organization_id,
            Payment.source_type == source_type,
            Payment.source_id.in_(ids),
        )
        .order_by(Payment.id)
    )
    for row in rows:
        found[row.source_id].append(PaymentOutput.model_validate(row))
    return found


def open_shift(ctx: Context, data: ShiftOpen) -> ShiftOutput:
    device = get_device(ctx, data.device_id)
    if not device.is_active:
        raise RuleViolation("This till is switched off.", code="device_inactive")
    if current_shift(ctx, device.id):
        raise Conflict("This till is already open.", code="shift_open")
    shift = Shift(
        id=new_id(),
        organization_id=ctx.organization_id,
        branch_id=device.branch_id,
        device_id=device.id,
        opened_by=ctx.user_id,
        opened_at=datetime.now(UTC),
        opening_float=data.opening_float,
    )
    ctx.db.add(shift)
    ctx.db.flush()
    record(ctx, "till.opened", "shift", shift.id, till=device.code, cash=data.opening_float)
    return describe_shift(ctx, shift)


def current_shift(ctx: Context, device_id: uuid.UUID) -> Shift | None:
    return ctx.db.scalar(
        select(Shift).where(
            Shift.organization_id == ctx.organization_id,
            Shift.device_id == device_id,
            Shift.closed_at.is_(None),
        )
    )


def use_shift(ctx: Context, shift_id: uuid.UUID) -> Shift:
    """The open shift, held open until this transaction ends."""
    shift = _shift(ctx, shift_id, lock="share")
    if shift.closed_at:
        raise Conflict("This till was closed. Open it again to continue.", code="shift_closed")
    return shift


def shift_for_offline_sale(ctx: Context, shift_id: uuid.UUID) -> Shift:
    """Late sales still belong to their own shift, even if the till was closed meanwhile."""
    return _shift(ctx, shift_id, lock="update")


def add_to_closed_shift(ctx: Context, shift: Shift, sale_id: uuid.UUID, cash: Decimal) -> None:
    """Correct the count of a till that was closed before a sale made offline arrived.

    The cash was already in the drawer when it was counted, so it was recorded as cash over (or
    less cash short). The sale itself now explains it.
    """
    if shift.closed_at is None or shift.expected_cash is None or not cash:
        return
    shift.expected_cash += cash
    accounting.post(
        ctx,
        source_type="late_sale",
        source_id=sale_id,
        branch_id=shift.branch_id,
        description="Till count corrected for a sale that arrived late",
        lines=[debit(chart.CASH, -cash), credit(chart.CASH_OVER_SHORT, -cash)],
    )


def _shift(ctx: Context, shift_id: uuid.UUID, *, lock: str | None = None) -> Shift:
    query = select(Shift).where(Shift.organization_id == ctx.organization_id, Shift.id == shift_id)
    if lock:
        query = query.with_for_update(read=lock == "share")
    shift = ctx.db.scalar(query)
    if shift is None:
        raise NotFound("Shift not found.")
    ctx.require_branch(shift.branch_id)
    return shift


def _totals(ctx: Context, shift_id: uuid.UUID) -> dict[str, Decimal]:
    rows = ctx.db.execute(
        select(Payment.method, func.sum(Payment.amount))
        .where(Payment.organization_id == ctx.organization_id, Payment.shift_id == shift_id)
        .group_by(Payment.method)
    )
    return dict(list(rows))


def _expected_cash(ctx: Context, shift: Shift) -> Decimal:
    moved = ZERO
    rows = ctx.db.execute(
        select(CashMovement.kind, func.sum(CashMovement.amount))
        .where(
            CashMovement.organization_id == ctx.organization_id, CashMovement.shift_id == shift.id
        )
        .group_by(CashMovement.kind)
    )
    for kind, amount in rows:
        moved += amount if kind == "from_bank" else -amount
    return shift.opening_float + _totals(ctx, shift.id).get("cash", ZERO) + moved


def move_cash(ctx: Context, shift_id: uuid.UUID, data: CashMovementInput) -> ShiftOutput:
    shift = _shift(ctx, shift_id, lock="update")
    if shift.closed_at:
        raise Conflict("This till was closed.", code="shift_closed")
    if data.kind != "from_bank" and data.amount > _expected_cash(ctx, shift):
        raise RuleViolation("There is not that much cash in the till.", code="not_enough_cash")
    movement = CashMovement(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "cash_movement", "CSH"),
        shift_id=shift.id,
        **data.model_dump(),
    )
    ctx.db.add(movement)
    ctx.db.flush()
    other = chart.OWNER_DRAWINGS if data.kind == "to_owner" else chart.BANK
    signed = data.amount if data.kind == "from_bank" else -data.amount
    accounting.post(
        ctx,
        source_type="cash_movement",
        source_id=movement.id,
        branch_id=shift.branch_id,
        reference=movement.number,
        description=f"Till cash: {data.note or data.kind.replace('_', ' ')}",
        lines=[debit(chart.CASH, signed), credit(other, signed)],
    )
    record(ctx, "till.cash_moved", "shift", shift.id, kind=data.kind, amount=data.amount)
    return describe_shift(ctx, shift)


def take_from_till(
    ctx: Context, shift_id: uuid.UUID, branch_id: uuid.UUID, method: str, amount: Decimal
) -> None:
    """Check that an open till at this branch holds enough cash to pay something out."""
    if method != "cash":
        raise RuleViolation("Only cash can come out of a till.")
    shift = _shift(ctx, shift_id, lock="update")
    if shift.closed_at:
        raise Conflict("This till was closed.", code="shift_closed")
    if shift.branch_id != branch_id:
        raise RuleViolation("This till belongs to another branch.")
    if amount > _expected_cash(ctx, shift):
        raise RuleViolation("There is not that much cash in the till.", code="not_enough_cash")


def open_shift_of(ctx: Context, source_type: str, source_id: uuid.UUID) -> uuid.UUID | None:
    """The till a payment came from, if it is still open."""
    return ctx.db.scalar(
        select(Shift.id)
        .join(
            Payment,
            (Payment.organization_id == Shift.organization_id) & (Payment.shift_id == Shift.id),
        )
        .where(
            Payment.organization_id == ctx.organization_id,
            Payment.source_type == source_type,
            Payment.source_id == source_id,
            Shift.closed_at.is_(None),
        )
        .with_for_update(of=Shift)
    )


def close_shift(ctx: Context, shift_id: uuid.UUID, data: ShiftClose) -> ShiftOutput:
    shift = _shift(ctx, shift_id, lock="update")
    if shift.closed_at:
        raise Conflict("This till is already closed.", code="shift_closed")
    if shift.opened_by != ctx.user_id:
        ctx.require(Permission.SHIFTS_MANAGE)
    expected = _expected_cash(ctx, shift)
    difference = data.counted_cash - expected
    shift.expected_cash = expected
    shift.counted_cash = data.counted_cash
    shift.closed_at = datetime.now(UTC)
    shift.closed_by = ctx.user_id
    shift.note = data.note
    accounting.post(
        ctx,
        source_type="shift",
        source_id=shift.id,
        branch_id=shift.branch_id,
        description="Till counted: difference",
        lines=[debit(chart.CASH, difference), credit(chart.CASH_OVER_SHORT, difference)],
    )
    record(
        ctx,
        "till.closed",
        "shift",
        shift.id,
        expected=expected,
        counted=data.counted_cash,
        difference=difference,
    )
    ctx.db.flush()
    return describe_shift(ctx, shift)


def describe_shift(ctx: Context, shift: Shift) -> ShiftOutput:
    closed = shift.closed_at is not None
    may_see = closed or ctx.can(Permission.SHIFTS_MANAGE)
    expected = shift.expected_cash if closed else _expected_cash(ctx, shift) if may_see else None
    difference = None
    if shift.counted_cash is not None and shift.expected_cash is not None:
        difference = shift.counted_cash - shift.expected_cash
    return ShiftOutput(
        id=shift.id,
        branch_id=shift.branch_id,
        device_id=shift.device_id,
        opened_by=shift.opened_by,
        opened_at=shift.opened_at,
        opening_float=shift.opening_float,
        closed_at=shift.closed_at,
        expected_cash=expected,
        counted_cash=shift.counted_cash,
        difference=difference,
        note=shift.note,
        totals=[
            MethodTotal(method=method, amount=amount)
            for method, amount in sorted(_totals(ctx, shift.id).items())
        ]
        if may_see
        else [],
    )


def list_shifts(
    ctx: Context, *, branch_id: uuid.UUID, cursor: uuid.UUID | None, limit: int
) -> list[ShiftOutput]:
    ctx.require_branch(branch_id)
    query = select(Shift).where(
        Shift.organization_id == ctx.organization_id, Shift.branch_id == branch_id
    )
    if cursor:
        query = query.where(Shift.id < cursor)
    rows = ctx.db.scalars(query.order_by(Shift.id.desc()).limit(limit)).all()
    return [describe_shift(ctx, shift) for shift in rows]


def shift_output(ctx: Context, device_id: uuid.UUID) -> ShiftOutput | None:
    get_device(ctx, device_id)
    shift = current_shift(ctx, device_id)
    return describe_shift(ctx, shift) if shift else None
