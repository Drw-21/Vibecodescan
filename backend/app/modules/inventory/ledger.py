"""The stock engine: every quantity change in the system happens here.

Cost is a weighted average per branch and variant. ``stock_costs`` rows are locked in a fixed
order, so simultaneous sales of the same items wait for each other and can never deadlock.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.context import Context
from app.core.errors import Conflict, RuleViolation
from app.core.ids import new_id
from app.core.money import ZERO
from app.modules.catalog.repository import Item
from app.modules.catalog.service import get_items
from app.modules.inventory.models import Batch, StockBalance, StockCost, StockMovement

VALUE_STEP = Decimal("0.0001")
COST_STEP = Decimal("0.000001")


@dataclass(frozen=True)
class Source:
    """The record that caused a movement."""

    kind: str
    source_type: str
    source_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class Taking:
    """Stock to remove. Without a batch, the earliest to expire goes first."""

    variant_id: uuid.UUID
    quantity: Decimal
    batch_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Adding:
    variant_id: uuid.UUID
    quantity: Decimal
    value: Decimal
    batch_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Taken:
    """What was removed for ``request`` (its position in the list), and what it had cost."""

    request: int
    variant_id: uuid.UUID
    batch_id: uuid.UUID | None
    quantity: Decimal
    value: Decimal
    short: Decimal = ZERO


@dataclass(frozen=True)
class Added:
    value: Decimal
    # Goods sold before they arrived were costed at an estimate. This is the difference.
    correction: Decimal

    @property
    def inventory_change(self) -> Decimal:
        return self.value - self.correction


def value_of(quantity: Decimal, unit_cost: Decimal) -> Decimal:
    return (quantity * unit_cost).quantize(VALUE_STEP, rounding=ROUND_HALF_UP)


def today(ctx: Context) -> date:
    return datetime.now(ctx.timezone).date()


def average_cost(cost: StockCost) -> Decimal:
    if cost.quantity > 0:
        return (cost.value / cost.quantity).quantize(COST_STEP, rounding=ROUND_HALF_UP)
    return cost.last_unit_cost


def lock_costs(
    ctx: Context, branch_id: uuid.UUID, variant_ids: set[uuid.UUID]
) -> dict[uuid.UUID, StockCost]:
    ordered = sorted(variant_ids)
    query = (
        select(StockCost)
        .where(
            StockCost.organization_id == ctx.organization_id,
            StockCost.branch_id == branch_id,
            StockCost.variant_id.in_(ordered),
        )
        .order_by(StockCost.variant_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    costs = {cost.variant_id: cost for cost in ctx.db.scalars(query)}
    missing = [item for item in ordered if item not in costs]
    if missing:
        ctx.db.execute(
            insert(StockCost)
            .values(
                [
                    {
                        "id": new_id(),
                        "organization_id": ctx.organization_id,
                        "branch_id": branch_id,
                        "variant_id": variant_id,
                        "quantity": ZERO,
                        "value": ZERO,
                        "last_unit_cost": ZERO,
                    }
                    for variant_id in missing
                ]
            )
            .on_conflict_do_nothing()
        )
        costs = {cost.variant_id: cost for cost in ctx.db.scalars(query)}
    return costs


def _load_balances(
    ctx: Context, branch_id: uuid.UUID, variant_ids: set[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[StockBalance, Batch | None]]]:
    """Balances in the order they should be used: earliest expiry first."""
    rows = ctx.db.execute(
        select(StockBalance, Batch)
        .outerjoin(
            Batch,
            (Batch.organization_id == StockBalance.organization_id)
            & (Batch.id == StockBalance.batch_id),
        )
        .where(
            StockBalance.organization_id == ctx.organization_id,
            StockBalance.branch_id == branch_id,
            StockBalance.variant_id.in_(variant_ids),
        )
        .order_by(Batch.expiry_date.asc().nulls_last(), Batch.id)
        .execution_options(populate_existing=True)
    )
    found: dict[uuid.UUID, list[tuple[StockBalance, Batch | None]]] = defaultdict(list)
    for balance, batch in rows:
        found[balance.variant_id].append((balance, batch))
    return found


def is_sellable(batch: Batch | None, day: date) -> bool:
    if batch is None:
        return True
    return batch.status == "ok" and (batch.expiry_date is None or batch.expiry_date >= day)


def take(
    ctx: Context,
    branch_id: uuid.UUID,
    requests: Sequence[Taking],
    source: Source,
    *,
    allow_shortage: bool = False,
    include_unsellable: bool = False,
) -> list[Taken]:
    """Remove stock at average cost.

    ``allow_shortage`` is for sales that already happened offline: the missing part goes
    below zero and is reported in ``Taken.short``. Everything else is refused if stock is short.
    """
    items = get_items(ctx, {request.variant_id for request in requests})
    stocked = {key for key, item in items.items() if item.product.kind == "goods"}
    costs = lock_costs(ctx, branch_id, stocked)
    balances = _load_balances(ctx, branch_id, stocked)
    day = today(ctx)
    taken: list[Taken] = []
    problems: list[dict[str, Any]] = []
    for position, request in enumerate(requests):
        if request.variant_id not in stocked:
            continue
        rows = balances[request.variant_id]
        usable = [
            (balance, batch)
            for balance, batch in rows
            if balance.quantity > 0
            and (request.batch_id is None or balance.batch_id == request.batch_id)
            and (include_unsellable or is_sellable(batch, day))
        ]
        # Oversold stock must have come from some batch, so that much is not really there.
        oversold = ZERO
        if request.batch_id is None:
            oversold = sum((min(ZERO, b.quantity) for b, _ in rows if b.batch_id is None), ZERO)
        available = max(ZERO, sum((balance.quantity for balance, _ in usable), ZERO) + oversold)
        short = max(ZERO, request.quantity - available)
        if short and not allow_shortage:
            problems.append(_shortage(items[request.variant_id], request, available))
            continue
        remaining = request.quantity - short
        cost = costs[request.variant_id]
        for balance, _ in usable:
            if remaining <= 0:
                break
            amount = min(remaining, balance.quantity)
            balance.quantity -= amount
            remaining -= amount
            value = _reduce(cost, amount)
            taken.append(Taken(position, request.variant_id, balance.batch_id, amount, value))
        if short:
            loose = _balance(ctx, rows, branch_id, request.variant_id, None)
            loose.quantity -= short
            value = _reduce(cost, short)
            taken.append(Taken(position, request.variant_id, None, short, value, short))
    if problems:
        raise Conflict(problems[0]["message"], code="insufficient_stock", items=problems)
    for piece in taken:
        _record(ctx, branch_id, piece.variant_id, piece.batch_id, -piece.quantity, -piece.value,
                source)  # fmt: skip
    ctx.db.flush()
    return taken


def _shortage(item: Item, request: Taking, available: Decimal) -> dict[str, Any]:
    shown = f"{available.normalize():f}"
    return {
        "variant_id": str(request.variant_id),
        "available": shown,
        "requested": f"{request.quantity.normalize():f}",
        "message": f"Only {shown} {item.variant.unit} of {item.label} can be used.",
    }


def _reduce(cost: StockCost, quantity: Decimal) -> Decimal:
    """Take value out at the average cost. The last unit takes whatever value is left."""
    unit = average_cost(cost)
    if cost.quantity > 0 and quantity >= cost.quantity:
        value = cost.value + value_of(quantity - cost.quantity, unit)
    else:
        value = value_of(quantity, unit)
    cost.last_unit_cost = unit
    cost.quantity -= quantity
    cost.value -= value
    return value


def add(
    ctx: Context,
    branch_id: uuid.UUID,
    additions: Sequence[Adding],
    source: Source,
    *,
    allow_no_batch: bool = False,
) -> Added:
    """Bring stock in at a known value."""
    items = get_items(ctx, {addition.variant_id for addition in additions})
    stocked = [item for item in additions if items[item.variant_id].product.kind == "goods"]
    wanted = {addition.variant_id for addition in stocked}
    costs = lock_costs(ctx, branch_id, wanted)
    balances = _load_balances(ctx, branch_id, wanted)
    total = correction = ZERO
    for addition in stocked:
        item = items[addition.variant_id]
        if item.product.track_batches and addition.batch_id is None and not allow_no_batch:
            raise RuleViolation(f"{item.label} needs a batch number.", code="batch_required")
        cost = costs[addition.variant_id]
        unit = addition.value / addition.quantity
        owed = min(addition.quantity, max(ZERO, -cost.quantity))
        difference = value_of(owed, unit - average_cost(cost)) if owed else ZERO
        cost.quantity += addition.quantity
        cost.value += addition.value - difference
        if cost.quantity == 0 and cost.value:
            difference += cost.value
            cost.value = ZERO
        cost.last_unit_cost = unit.quantize(COST_STEP, rounding=ROUND_HALF_UP)
        rows = balances[addition.variant_id]
        balance = _balance(ctx, rows, branch_id, addition.variant_id, addition.batch_id)
        balance.quantity += addition.quantity
        _record(ctx, branch_id, addition.variant_id, addition.batch_id, addition.quantity,
                addition.value, source)  # fmt: skip
        if difference:
            corrected = Source(
                "cost_correction", source.source_type, source.source_id, source.occurred_at
            )
            _record(ctx, branch_id, addition.variant_id, None, ZERO, -difference, corrected)
        total += addition.value
        correction += difference
    ctx.db.flush()
    return Added(total, correction)


def _balance(
    ctx: Context,
    rows: list[tuple[StockBalance, Batch | None]],
    branch_id: uuid.UUID,
    variant_id: uuid.UUID,
    batch_id: uuid.UUID | None,
) -> StockBalance:
    for balance, _ in rows:
        if balance.batch_id == batch_id:
            return balance
    balance = StockBalance(
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        variant_id=variant_id,
        batch_id=batch_id,
        quantity=ZERO,
    )
    ctx.db.add(balance)
    rows.append((balance, None))
    return balance


def _record(
    ctx: Context,
    branch_id: uuid.UUID,
    variant_id: uuid.UUID,
    batch_id: uuid.UUID | None,
    quantity: Decimal,
    value: Decimal,
    source: Source,
) -> None:
    ctx.db.add(
        StockMovement(
            organization_id=ctx.organization_id,
            branch_id=branch_id,
            variant_id=variant_id,
            batch_id=batch_id,
            kind=source.kind,
            quantity=quantity,
            value=value,
            source_type=source.source_type,
            source_id=source.source_id,
            occurred_at=source.occurred_at,
            created_by=ctx.user_id,
        )
    )


def now_source(kind: str, source_type: str, source_id: uuid.UUID) -> Source:
    return Source(kind, source_type, source_id, datetime.now(UTC))


def ensure_batch(
    ctx: Context, item: Item, number: str | None, expiry_date: date | None
) -> uuid.UUID | None:
    """Find or create the batch being received. Returns None for goods without batches."""
    if not item.product.track_batches:
        return None
    if not number:
        raise RuleViolation(f"{item.label} needs a batch number.", code="batch_required")
    number = number.strip().upper()
    query = select(Batch).where(
        Batch.organization_id == ctx.organization_id,
        Batch.variant_id == item.variant.id,
        Batch.number == number,
    )
    batch = ctx.db.scalar(query)
    if batch is None:
        ctx.db.execute(
            insert(Batch)
            .values(
                id=new_id(),
                organization_id=ctx.organization_id,
                variant_id=item.variant.id,
                number=number,
                expiry_date=expiry_date,
                status="ok",
            )
            .on_conflict_do_nothing()
        )
        batch = ctx.db.scalars(query).one()
    if expiry_date and batch.expiry_date != expiry_date:
        raise Conflict(
            f"Batch {number} of {item.label} is already recorded with another expiry date.",
            code="batch_expiry_differs",
        )
    return batch.id


def match_shortage(
    ctx: Context, branch_id: uuid.UUID, variant_id: uuid.UUID, batch_id: uuid.UUID
) -> Decimal:
    """Say which batch goods sold offline came from. Returns how much was matched.

    The total does not change: the batch goes down, and the unexplained shortage goes up to zero.
    """
    lock_costs(ctx, branch_id, {variant_id})
    rows = _load_balances(ctx, branch_id, {variant_id})[variant_id]
    loose = next((b for b, _ in rows if b.batch_id is None and b.quantity < 0), None)
    if loose is None:
        raise Conflict("This shortage was already settled.", code="nothing_short")
    batch = next((b for b, _ in rows if b.batch_id == batch_id and b.quantity > 0), None)
    if batch is None:
        raise RuleViolation("This batch has none left here.", code="batch_empty")
    amount = min(-loose.quantity, batch.quantity)
    batch.quantity -= amount
    loose.quantity += amount
    source = now_source("batch_match", "batch", batch_id)
    _record(ctx, branch_id, variant_id, batch_id, -amount, ZERO, source)
    _record(ctx, branch_id, variant_id, None, amount, ZERO, source)
    ctx.db.flush()
    return amount
