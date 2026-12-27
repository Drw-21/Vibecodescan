"""What to reorder, what is running out, and what is not selling."""

import math
import statistics
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from app.core.context import Context
from app.core.money import ZERO, round_money
from app.modules.insights import repository
from app.modules.insights.schemas import StockAdvice, StockInsights
from app.modules.inventory import ledger
from app.modules.inventory import repository as inventory
from app.modules.purchasing import repository as purchasing
from app.modules.reporting import repository as reporting
from app.modules.reporting.service import scope_of

DEFAULT_COVER_DAYS = 14
# Used only when neither the supplier's record nor past deliveries say anything.
ASSUMED_LEAD_DAYS = Decimal(7)
RECENT_DAYS = 56
MIN_AVERAGE_DAYS = 14
FORECAST_HORIZON = 28
FORECAST_MAX_AGE_DAYS = 10
DEAD_DAYS = 90
SLOW_DAYS = 180
# Extra stock for busy spells: covers about 9 in 10 delivery periods.
SAFETY_FACTOR = 1.28
STEP = Decimal("0.001")


def stock_insights(
    ctx: Context, branch_id: uuid.UUID, cover_days: int = DEFAULT_COVER_DAYS
) -> StockInsights:
    ctx.require_branch(branch_id)
    org, today = ctx.organization_id, ledger.today(ctx)
    levels = [
        row
        for row in inventory.stock_levels(ctx.db, org, branch_id, today)
        if row[0].is_active or row[2]
    ]
    scope = scope_of(
        ctx, today - timedelta(days=RECENT_DAYS), today - timedelta(days=1), [branch_id]
    )
    recent: dict[uuid.UUID, dict[date, float]] = defaultdict(dict)
    for day, _, variant_id, quantity in repository.daily_demand(ctx.db, scope, ctx.timezone.key):
        recent[variant_id][day] = float(quantity)
    forecasts = {
        run.variant_id: run
        for run in repository.latest_runs(
            ctx.db, org, ["demand"], since=today - timedelta(days=FORECAST_MAX_AGE_DAYS)
        )
        if run.branch_id == branch_id and run.horizon == FORECAST_HORIZON and run.total is not None
    }
    stocked = repository.first_stocked(ctx.db, org, branch_id)
    sold = repository.first_and_last_sales(ctx.db, org, [branch_id])
    suppliers = repository.last_suppliers(ctx.db, org)
    measured = purchasing.lead_times(ctx.db, org)
    arriving = purchasing.on_order(ctx.db, org, branch_id)
    batches: dict[uuid.UUID, list[tuple[date, Decimal]]] = defaultdict(list)
    for variant_id, expiry, quantity in repository.usable_batches(ctx.db, org, branch_id, today):
        batches[variant_id].append((expiry, quantity))

    items = []
    for variant, product, _, sellable, cost in levels:
        started = stocked.get(variant.id)
        age = (today - started.astimezone(ctx.timezone).date()).days if started else 0
        days = min(age, RECENT_DAYS)
        series = [
            max(recent[variant.id].get(today - timedelta(days=back), 0.0), 0.0)
            for back in range(1, days + 1)
        ]
        daily: Decimal | None = None
        basis = "none"
        run = forecasts.get(variant.id)
        if run is not None and run.total is not None:
            daily, basis = run.total / run.horizon, "forecast"
        elif days >= MIN_AVERAGE_DAYS:
            daily, basis = Decimal(str(sum(series) / days)), "average"
        spread = statistics.pstdev(series) if days >= MIN_AVERAGE_DAYS else 0.0

        supplier_id, supplier_name, promised = suppliers.get(variant.id, (None, None, None))
        lead, lead_basis = ASSUMED_LEAD_DAYS, "assumed"
        if supplier_id in measured and measured[supplier_id][1] >= 2:
            lead, lead_basis = measured[supplier_id][0], "measured"
        elif promised is not None:
            lead, lead_basis = Decimal(promised), "promised"

        on_order = arriving.get(variant.id, ZERO)
        available = sellable + on_order
        left = sellable / daily if daily else None
        risk = _risk(sellable, daily, left, lead, cover_days)
        suggested = ZERO
        if daily:
            safety = Decimal(str(SAFETY_FACTOR * spread * math.sqrt(float(lead))))
            order_at = max(daily * lead + safety, variant.reorder_level)
            if available <= order_at:
                safety = Decimal(str(SAFETY_FACTOR * spread * math.sqrt(float(lead) + cover_days)))
                target = daily * (lead + cover_days) + safety
                suggested = Decimal(math.ceil(max(target - available, variant.reorder_quantity)))
        elif variant.reorder_level > 0 and available <= variant.reorder_level:
            # Too new for a demand figure, so the business's own reorder settings decide.
            suggested = max(variant.reorder_quantity, variant.reorder_level - available)

        average = ledger.average_cost(cost) if cost else ZERO
        excess = max(sellable - daily * SLOW_DAYS, ZERO) if daily is not None else ZERO
        last = sold[variant.id][1].astimezone(ctx.timezone).date() if variant.id in sold else None
        idle = (today - last).days if last else age
        movement = "new" if age < DEAD_DAYS and last is None else "moving"
        if sellable > 0 and age >= DEAD_DAYS and idle >= DEAD_DAYS:
            movement, excess = "dead", sellable
        elif left is not None and left > SLOW_DAYS:
            movement = "slow"
        expiring = _unsold_at_expiry(batches[variant.id], daily, today)
        items.append(
            StockAdvice(
                variant_id=variant.id,
                label=" ".join(filter(None, [product.name, variant.name])),
                unit=variant.unit,
                sellable=sellable,
                on_order=on_order,
                basis=basis,
                daily_demand=daily.quantize(STEP) if daily is not None else None,
                days_left=left.quantize(Decimal("0.1")) if left is not None else None,
                lead_days=lead,
                lead_basis=lead_basis,
                supplier_id=supplier_id,
                supplier_name=supplier_name,
                risk=risk,
                suggested_order=suggested,
                last_sold_on=last,
                movement=movement,
                stock_value=round_money(cost.value if cost else ZERO, ctx.currency),
                excess_quantity=excess.quantize(STEP),
                excess_value=round_money(excess * average, ctx.currency),
                expiry_quantity=expiring.quantize(STEP),
                expiry_value=round_money(expiring * average, ctx.currency),
            )
        )
    value = sum((item.stock_value for item in items), ZERO)
    order = {"out": 0, "high": 1, "medium": 2, "low": 3, "unknown": 4}
    return StockInsights(
        branch_id=branch_id,
        cover_days=cover_days,
        items=sorted(
            items, key=lambda item: (order[item.risk], item.days_left or ZERO, item.label)
        ),
        stock_value=value,
        excess_value=sum((item.excess_value for item in items), ZERO),
        dead_value=sum((item.stock_value for item in items if item.movement == "dead"), ZERO),
        expiry_value=sum((item.expiry_value for item in items), ZERO),
        turnover=_turnover(ctx, branch_id, value, today, list(sold.values())),
    )


def _risk(
    sellable: Decimal, daily: Decimal | None, left: Decimal | None, lead: Decimal, cover: int
) -> str:
    if daily is None:
        return "unknown"
    if daily == 0:
        return "low"
    if sellable <= 0:
        return "out"
    assert left is not None  # noqa: S101 - there is demand, so days left is known
    if left <= lead:
        return "high"
    return "medium" if left <= lead + cover else "low"


def _unsold_at_expiry(
    batches: list[tuple[date, Decimal]], daily: Decimal | None, today: date
) -> Decimal:
    """What is left of each batch on its last day, if the soonest to expire is sold first."""
    if daily is None:
        return ZERO
    used = wasted = ZERO
    for expiry, quantity in batches:
        can_sell = max(daily * ((expiry - today).days + 1) - used, ZERO)
        taken = min(quantity, can_sell)
        used += taken
        wasted += quantity - taken
    return wasted


def _turnover(
    ctx: Context,
    branch_id: uuid.UUID,
    value: Decimal,
    today: date,
    sold: list[tuple[datetime, datetime]],
) -> Decimal | None:
    if not sold or value <= 0:
        return None
    first = min(start for start, _ in sold).astimezone(ctx.timezone).date()
    days = min((today - first).days, 365)
    if days < DEAD_DAYS:
        return None
    _, cost, _ = reporting.totals(
        ctx.db,
        reporting.Scope(
            ctx.organization_id,
            [branch_id],
            datetime.combine(today - timedelta(days=days), time(0), ctx.timezone),
            datetime.combine(today, time(0), ctx.timezone),
        ),
    )
    return (cost * 365 / days / value).quantize(Decimal("0.1"))
