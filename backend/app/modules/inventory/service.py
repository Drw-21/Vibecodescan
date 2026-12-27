import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.core.context import Context
from app.core.errors import Conflict, Forbidden, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.money import ZERO
from app.core.permissions import Permission
from app.modules.accounting import chart
from app.modules.accounting import service as accounting
from app.modules.accounting.service import credit, debit
from app.modules.audit.service import record
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Variant
from app.modules.catalog.schemas import CategoryInput, PackCreate, ProductCreate, VariantCreate
from app.modules.inventory import ledger, repository
from app.modules.inventory.ledger import Adding, Taking, now_source
from app.modules.inventory.models import (
    Batch,
    StockAdjustment,
    StockAdjustmentLine,
    StockBalance,
    StockCost,
    StockTransfer,
    StockTransferLine,
)
from app.modules.inventory.schemas import (
    ADDING_KINDS,
    AdjustmentCreate,
    AdjustmentLineInput,
    AdjustmentLineOutput,
    AdjustmentOutput,
    BatchOutput,
    CountCreate,
    ImportRequest,
    ImportResult,
    MovementOutput,
    StockOutput,
    TransferCreate,
    TransferLineOutput,
    TransferOutput,
    TransferReceive,
)
from app.modules.organizations.service import get_branch
from app.modules.platform.service import next_number

Label = tuple[str, str | None]


def refuse_tracking_change_with_stock(ctx: Context, product_id: uuid.UUID) -> None:
    has_stock = ctx.db.scalar(
        select(StockBalance.id)
        .join(
            Variant,
            (Variant.organization_id == StockBalance.organization_id)
            & (Variant.id == StockBalance.variant_id),
        )
        .where(
            StockBalance.organization_id == ctx.organization_id,
            Variant.product_id == product_id,
            StockBalance.quantity != 0,
        )
        .limit(1)
    )
    if has_stock:
        raise RuleViolation(
            "Batch tracking can only change while there is no stock.", code="has_stock"
        )


# ---- What is in stock ----


def list_stock(ctx: Context, branch_id: uuid.UUID, **filters: Any) -> list[StockOutput]:
    get_branch(ctx, branch_id)
    see_costs = ctx.can(Permission.COSTS_VIEW)
    rows = repository.stock_levels(
        ctx.db, ctx.organization_id, branch_id, ledger.today(ctx), **filters
    )
    return [
        StockOutput(
            id=variant.id,
            product_id=product.id,
            label=f"{product.name} {variant.name}" if variant.name else product.name,
            sku=variant.sku,
            unit=variant.unit,
            track_batches=product.track_batches,
            on_hand=on_hand,
            sellable=sellable,
            reorder_level=variant.reorder_level,
            is_low=variant.reorder_level > 0 and sellable <= variant.reorder_level,
            average_cost=ledger.average_cost(cost) if see_costs and cost else None,
            value=(cost.value if cost else ZERO) if see_costs else None,
        )
        for variant, product, on_hand, sellable, cost in rows
    ]


def list_batches(
    ctx: Context,
    branch_id: uuid.UUID,
    *,
    variant_id: uuid.UUID | None = None,
    expiring_within_days: int | None = None,
) -> list[BatchOutput]:
    get_branch(ctx, branch_id)
    day = ledger.today(ctx)
    by = None if expiring_within_days is None else day + timedelta(days=expiring_within_days)
    rows = repository.batches(
        ctx.db, ctx.organization_id, branch_id, variant_id=variant_id, expiring_by=by
    )
    return [
        BatchOutput(
            id=batch.id if batch else None,
            variant_id=variant.id,
            label=f"{product.name} {variant.name}" if variant.name else product.name,
            unit=variant.unit,
            number=batch.number if batch else None,
            expiry_date=batch.expiry_date if batch else None,
            status=batch.status if batch else "ok",
            quantity=balance.quantity,
            is_expired=bool(batch and batch.expiry_date and batch.expiry_date < day),
        )
        for balance, batch, variant, product in rows
    ]


def set_batch_status(ctx: Context, batch_ids: Collection[uuid.UUID], status: str) -> None:
    """Block batches from sale everywhere, or release them."""
    rows = ctx.db.scalars(
        select(Batch)
        .where(Batch.organization_id == ctx.organization_id, Batch.id.in_(batch_ids))
        .order_by(Batch.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(rows) != len(batch_ids):
        raise NotFound("Batch not found.")
    for row in rows:
        row.status = status
    ctx.db.flush()


def list_movements(ctx: Context, branch_id: uuid.UUID, **filters: Any) -> list[MovementOutput]:
    get_branch(ctx, branch_id)
    see_costs = ctx.can(Permission.COSTS_VIEW)
    rows = repository.movements(ctx.db, ctx.organization_id, branch_id=branch_id, **filters)
    return [
        MovementOutput.model_validate(row).model_copy(update={} if see_costs else {"value": None})
        for row in rows
    ]


def _labels(ctx: Context, lines: Iterable[Any]) -> dict[uuid.UUID, Label]:
    """The product name and batch number to show for each line."""
    lines = list(lines)
    items = catalog.get_items(ctx, {line.variant_id for line in lines})
    numbers = repository.batch_numbers(
        ctx.db, ctx.organization_id, {line.batch_id for line in lines if line.batch_id}
    )
    return {
        line.id: (
            items[line.variant_id].label,
            numbers.get(line.batch_id) if line.batch_id else None,
        )
        for line in lines
    }


# ---- Adjustments and counts ----


def create_adjustment(ctx: Context, data: AdjustmentCreate) -> AdjustmentOutput:
    get_branch(ctx, data.branch_id, must_be_active=True)
    items = catalog.get_items(ctx, {line.variant_id for line in data.lines})
    adding = data.kind in ADDING_KINDS
    lines = []
    for line in data.lines:
        item = items[line.variant_id]
        if item.product.kind != "goods":
            raise RuleViolation(f"{item.label} is a service and has no stock.")
        if data.kind == "opening" and line.unit_cost is None:
            raise RuleViolation(f"Enter what one {item.variant.unit} of {item.label} cost.")
        if adding:
            batch_id = ledger.ensure_batch(ctx, item, line.batch_number, line.expiry_date)
        else:
            batch_id = line.batch_id
            if item.product.track_batches and batch_id is None:
                raise RuleViolation(f"Choose the batch of {item.label}.", code="batch_required")
        lines.append(
            StockAdjustmentLine(
                organization_id=ctx.organization_id,
                variant_id=line.variant_id,
                batch_id=batch_id,
                quantity=line.quantity if adding else -line.quantity,
                unit_cost=line.unit_cost if adding else None,
            )
        )
    return _save_adjustment(ctx, data.branch_id, data.kind, data.reason, lines)


def create_count(ctx: Context, data: CountCreate) -> AdjustmentOutput:
    """Compare a physical count with the records, and correct the records."""
    get_branch(ctx, data.branch_id, must_be_active=True)
    items = catalog.get_items(ctx, {line.variant_id for line in data.lines})
    ledger.lock_costs(ctx, data.branch_id, set(items))
    recorded: dict[tuple[uuid.UUID, uuid.UUID | None], Decimal] = {
        (variant_id, batch_id): quantity
        for variant_id, batch_id, quantity in ctx.db.execute(
            select(StockBalance.variant_id, StockBalance.batch_id, StockBalance.quantity).where(
                StockBalance.organization_id == ctx.organization_id,
                StockBalance.branch_id == data.branch_id,
                StockBalance.variant_id.in_(items),
            )
        )
    }
    lines = []
    for line in data.lines:
        item = items[line.variant_id]
        if item.product.track_batches and line.batch_id is None:
            raise RuleViolation(f"Count each batch of {item.label}.", code="batch_required")
        expected = recorded.get((line.variant_id, line.batch_id), ZERO)
        lines.append(
            StockAdjustmentLine(
                organization_id=ctx.organization_id,
                variant_id=line.variant_id,
                batch_id=line.batch_id,
                quantity=line.counted - expected,
                counted=line.counted,
            )
        )
    return _save_adjustment(ctx, data.branch_id, "count", data.reason, lines)


def _save_adjustment(
    ctx: Context,
    branch_id: uuid.UUID,
    kind: str,
    reason: str | None,
    lines: Sequence[StockAdjustmentLine],
) -> AdjustmentOutput:
    adjustment = StockAdjustment(
        id=new_id(),
        organization_id=ctx.organization_id,
        branch_id=branch_id,
        number=next_number(ctx, "stock_adjustment", "ADJ"),
        kind=kind,
        reason=reason,
        requested_by=ctx.user_id,
        status="pending",
    )
    ctx.db.add(adjustment)
    ctx.db.flush()
    for line in lines:
        line.adjustment_id = adjustment.id
    ctx.db.add_all(lines)
    ctx.db.flush()
    record(
        ctx,
        "stock_adjustment.requested",
        "stock_adjustment",
        adjustment.id,
        number=adjustment.number,
        kind=kind,
        reason=reason,
    )
    if ctx.can(Permission.STOCK_APPROVE):
        _post_adjustment(ctx, adjustment, lines)
    return get_adjustment(ctx, adjustment.id)


def _post_adjustment(
    ctx: Context, adjustment: StockAdjustment, lines: Sequence[StockAdjustmentLine]
) -> None:
    source = now_source(adjustment.kind, "stock_adjustment", adjustment.id)
    branch_id = adjustment.branch_id
    removals = [
        Taking(line.variant_id, -line.quantity, line.batch_id)
        for line in lines
        if line.quantity < 0
    ]
    taken = (
        ledger.take(ctx, branch_id, removals, source, include_unsellable=True) if removals else []
    )
    additions = [line for line in lines if line.quantity > 0]
    costs = ledger.lock_costs(ctx, branch_id, {line.variant_id for line in additions})
    added = ledger.add(
        ctx,
        branch_id,
        [
            Adding(
                line.variant_id,
                line.quantity,
                ledger.value_of(
                    line.quantity,
                    ledger.average_cost(costs[line.variant_id])
                    if line.unit_cost is None
                    else line.unit_cost,
                ),
                line.batch_id,
            )
            for line in additions
        ],
        source,
    )
    removed = sum((piece.value for piece in taken), ZERO)
    other_side = chart.OPENING_BALANCE if adjustment.kind == "opening" else chart.STOCK_VARIANCE
    accounting.post(
        ctx,
        source_type="stock_adjustment",
        source_id=adjustment.id,
        branch_id=branch_id,
        reference=adjustment.number,
        description=f"Stock {adjustment.kind.replace('_', ' ')}: {adjustment.reason or 'no note'}",
        occurred_at=source.occurred_at,
        lines=[
            debit(chart.INVENTORY, added.inventory_change - removed),
            debit(chart.COST_OF_SALES, added.correction),
            credit(other_side, added.value - removed),
        ],
    )
    adjustment.status = "posted"
    adjustment.decided_by = ctx.user_id
    adjustment.decided_at = datetime.now(UTC)
    record(
        ctx,
        "stock_adjustment.posted",
        "stock_adjustment",
        adjustment.id,
        number=adjustment.number,
        value=added.value - removed,
    )
    ctx.db.flush()


def decide_adjustment(ctx: Context, adjustment_id: uuid.UUID, approve: bool) -> AdjustmentOutput:
    adjustment = ctx.db.scalar(
        select(StockAdjustment)
        .where(
            StockAdjustment.organization_id == ctx.organization_id,
            StockAdjustment.id == adjustment_id,
        )
        .options(selectinload(StockAdjustment.lines))
        .with_for_update()
    )
    if adjustment is None:
        raise NotFound("Stock change not found.")
    ctx.require_branch(adjustment.branch_id)
    if adjustment.status != "pending":
        raise Conflict("This was already decided.", code="already_decided")
    if approve:
        _post_adjustment(ctx, adjustment, adjustment.lines)
    else:
        adjustment.status = "rejected"
        adjustment.decided_by = ctx.user_id
        adjustment.decided_at = datetime.now(UTC)
        record(ctx, "stock_adjustment.rejected", "stock_adjustment", adjustment.id)
    ctx.db.flush()
    return get_adjustment(ctx, adjustment_id)


def list_adjustments(
    ctx: Context,
    *,
    status: str | None = None,
    adjustment_id: uuid.UUID | None = None,
    cursor: uuid.UUID | None = None,
    limit: int = 50,
) -> list[AdjustmentOutput]:
    query = select(StockAdjustment).where(StockAdjustment.organization_id == ctx.organization_id)
    if ctx.branch_ids is not None:
        query = query.where(StockAdjustment.branch_id.in_(ctx.branch_ids))
    if status:
        query = query.where(StockAdjustment.status == status)
    if adjustment_id:
        query = query.where(StockAdjustment.id == adjustment_id)
    if cursor:
        query = query.where(StockAdjustment.id < cursor)
    rows = ctx.db.scalars(
        query.order_by(StockAdjustment.id.desc())
        .limit(limit)
        .options(selectinload(StockAdjustment.lines))
        .execution_options(populate_existing=True)
    ).all()
    labels = _labels(ctx, (line for row in rows for line in row.lines))
    return [
        AdjustmentOutput(
            **{
                name: getattr(row, name)
                for name in AdjustmentOutput.model_fields
                if name != "lines"
            },
            lines=[
                AdjustmentLineOutput(
                    variant_id=line.variant_id,
                    batch_id=line.batch_id,
                    quantity=line.quantity,
                    counted=line.counted,
                    label=labels[line.id][0],
                    batch_number=labels[line.id][1],
                )
                for line in row.lines
            ],
        )
        for row in rows
    ]


def get_adjustment(ctx: Context, adjustment_id: uuid.UUID) -> AdjustmentOutput:
    found = list_adjustments(ctx, adjustment_id=adjustment_id)
    if not found:
        raise NotFound("Stock change not found.")
    return found[0]


# ---- Transfers between branches ----


def create_transfer(ctx: Context, data: TransferCreate) -> TransferOutput:
    get_branch(ctx, data.from_branch_id, must_be_active=True)
    _check_destination(ctx, data.to_branch_id)
    transfer = StockTransfer(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "stock_transfer", "TRF"),
        from_branch_id=data.from_branch_id,
        to_branch_id=data.to_branch_id,
        note=data.note,
        sent_by=ctx.user_id,
        status="in_transit",
    )
    ctx.db.add(transfer)
    ctx.db.flush()
    source = now_source("transfer_out", "stock_transfer", transfer.id)
    taken = ledger.take(
        ctx,
        data.from_branch_id,
        [Taking(line.variant_id, line.quantity, line.batch_id) for line in data.lines],
        source,
    )
    if not taken:
        raise RuleViolation("Services cannot be moved.")
    ctx.db.add_all(
        StockTransferLine(
            organization_id=ctx.organization_id,
            transfer_id=transfer.id,
            variant_id=piece.variant_id,
            batch_id=piece.batch_id,
            quantity=piece.quantity,
            value=piece.value,
        )
        for piece in taken
    )
    total = sum((piece.value for piece in taken), ZERO)
    accounting.post(
        ctx,
        source_type="stock_transfer_out",
        source_id=transfer.id,
        branch_id=data.from_branch_id,
        reference=transfer.number,
        description="Stock sent to another branch",
        occurred_at=source.occurred_at,
        lines=[debit(chart.GOODS_IN_TRANSIT, total), credit(chart.INVENTORY, total)],
    )
    record(ctx, "stock_transfer.sent", "stock_transfer", transfer.id, number=transfer.number)
    ctx.db.flush()
    return get_transfer(ctx, transfer.id)


def _check_destination(ctx: Context, branch_id: uuid.UUID) -> None:
    """Someone may send stock to a branch where they do not work."""
    get_branch(replace(ctx, branch_ids=None), branch_id, must_be_active=True)


def _open_transfer(ctx: Context, transfer_id: uuid.UUID) -> StockTransfer:
    transfer = ctx.db.scalar(
        select(StockTransfer)
        .where(
            StockTransfer.organization_id == ctx.organization_id, StockTransfer.id == transfer_id
        )
        .options(selectinload(StockTransfer.lines))
        .with_for_update()
    )
    if transfer is None:
        raise NotFound("Transfer not found.")
    if transfer.status != "in_transit":
        raise Conflict("This transfer is already finished.", code="already_finished")
    return transfer


def receive_transfer(ctx: Context, transfer_id: uuid.UUID, data: TransferReceive) -> TransferOutput:
    transfer = _open_transfer(ctx, transfer_id)
    ctx.require_branch(transfer.to_branch_id)
    received = {line.line_id: line.received for line in data.lines}
    if received.keys() - {line.id for line in transfer.lines}:
        raise NotFound("Transfer line not found.")
    for line in transfer.lines:
        line.received = received.get(line.id, line.quantity)
        if line.received > line.quantity:
            raise RuleViolation("More arrived than was sent. Record the extra as found stock.")
    _arrive(ctx, transfer, transfer.to_branch_id, "received")
    return get_transfer(ctx, transfer_id)


def cancel_transfer(ctx: Context, transfer_id: uuid.UUID) -> TransferOutput:
    """Put everything back where it came from."""
    transfer = _open_transfer(ctx, transfer_id)
    ctx.require_branch(transfer.from_branch_id)
    for line in transfer.lines:
        line.received = line.quantity
    _arrive(ctx, transfer, transfer.from_branch_id, "cancelled")
    return get_transfer(ctx, transfer_id)


def _arrive(ctx: Context, transfer: StockTransfer, branch_id: uuid.UUID, status: str) -> None:
    source = now_source("transfer_in", "stock_transfer", transfer.id)
    additions = [
        Adding(
            line.variant_id,
            line.received,
            line.value
            if line.received == line.quantity
            else ledger.value_of(line.received, line.value / line.quantity),
            line.batch_id,
        )
        for line in transfer.lines
        if line.received
    ]
    added = ledger.add(ctx, branch_id, additions, source)
    sent = sum((line.value for line in transfer.lines), ZERO)
    accounting.post(
        ctx,
        source_type="stock_transfer_in",
        source_id=transfer.id,
        branch_id=branch_id,
        reference=transfer.number,
        description="Stock received from another branch",
        occurred_at=source.occurred_at,
        lines=[
            debit(chart.INVENTORY, added.inventory_change),
            debit(chart.COST_OF_SALES, added.correction),
            debit(chart.STOCK_VARIANCE, sent - added.value, "Missing on arrival"),
            credit(chart.GOODS_IN_TRANSIT, sent),
        ],
    )
    transfer.status = status
    transfer.received_by = ctx.user_id
    transfer.received_at = source.occurred_at
    record(
        ctx,
        f"stock_transfer.{status}",
        "stock_transfer",
        transfer.id,
        number=transfer.number,
        missing_value=sent - added.value,
    )
    ctx.db.flush()


def list_transfers(
    ctx: Context,
    *,
    transfer_id: uuid.UUID | None = None,
    cursor: uuid.UUID | None = None,
    limit: int = 50,
) -> list[TransferOutput]:
    query = select(StockTransfer).where(StockTransfer.organization_id == ctx.organization_id)
    if ctx.branch_ids is not None:
        query = query.where(
            or_(
                StockTransfer.from_branch_id.in_(ctx.branch_ids),
                StockTransfer.to_branch_id.in_(ctx.branch_ids),
            )
        )
    if transfer_id:
        query = query.where(StockTransfer.id == transfer_id)
    if cursor:
        query = query.where(StockTransfer.id < cursor)
    rows = ctx.db.scalars(
        query.order_by(StockTransfer.id.desc())
        .limit(limit)
        .options(selectinload(StockTransfer.lines))
        .execution_options(populate_existing=True)
    ).all()
    labels = _labels(ctx, (line for row in rows for line in row.lines))
    return [
        TransferOutput(
            **{name: getattr(row, name) for name in TransferOutput.model_fields if name != "lines"},
            lines=[
                TransferLineOutput(
                    id=line.id,
                    variant_id=line.variant_id,
                    batch_id=line.batch_id,
                    quantity=line.quantity,
                    received=line.received,
                    label=labels[line.id][0],
                    batch_number=labels[line.id][1],
                )
                for line in row.lines
            ],
        )
        for row in rows
    ]


def get_transfer(ctx: Context, transfer_id: uuid.UUID) -> TransferOutput:
    found = list_transfers(ctx, transfer_id=transfer_id)
    if not found:
        raise NotFound("Transfer not found.")
    return found[0]


# ---- Import ----


def import_products(ctx: Context, data: ImportRequest) -> ImportResult:
    """Add products and their opening stock from a spreadsheet. All rows are saved, or none."""
    get_branch(ctx, data.branch_id, must_be_active=True)
    if any(row.opening_quantity > 0 for row in data.rows) and not (
        ctx.can(Permission.STOCK_ADJUST) and ctx.can(Permission.STOCK_APPROVE)
    ):
        raise Forbidden("You do not have permission to add opening stock.")
    categories = {item.name.lower(): item.id for item in catalog.list_categories(ctx)}
    opening: list[AdjustmentLineInput] = []
    for position, row in enumerate(data.rows, start=1):
        if row.category and row.category.lower() not in categories:
            category = catalog.create_category(ctx, CategoryInput(name=row.category))
            categories[row.category.lower()] = category.id
        try:
            product = catalog.create_product(
                ctx,
                ProductCreate(
                    name=row.name,
                    brand=row.brand,
                    category_id=categories[row.category.lower()] if row.category else None,
                    track_batches=bool(row.batch_number),
                    variants=[
                        VariantCreate(
                            name=row.variant,
                            sku=row.sku,
                            unit=row.unit,
                            reorder_level=row.reorder_level,
                            packs=[PackCreate(name=row.unit, price=row.price, barcode=row.barcode)],
                        )
                    ],
                ),
            )
        except Conflict as error:
            raise Conflict(f"Row {position}: {error.message}", code=error.code) from error
        if row.opening_quantity > 0:
            opening.append(
                AdjustmentLineInput(
                    variant_id=product.variants[0].id,
                    quantity=row.opening_quantity,
                    unit_cost=row.unit_cost,
                    batch_number=row.batch_number,
                    expiry_date=row.expiry_date,
                )
            )
    if opening:
        create_adjustment(
            ctx,
            AdjustmentCreate(
                branch_id=data.branch_id, kind="opening", reason="Imported", lines=opening
            ),
        )
    record(ctx, "products.imported", "product", None, count=len(data.rows))
    return ImportResult(products=len(data.rows), with_stock=len(opening))


def stock_value(ctx: Context, branch_id: uuid.UUID | None = None) -> Decimal:
    query = select(func.coalesce(func.sum(StockCost.value), ZERO)).where(
        StockCost.organization_id == ctx.organization_id
    )
    if branch_id:
        query = query.where(StockCost.branch_id == branch_id)
    return ctx.db.scalar(query) or ZERO
