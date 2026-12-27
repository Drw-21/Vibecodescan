"""What changed, what is really rising or falling, and when the business is busy."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from app.core.context import Context
from app.core.money import ZERO, round_money
from app.modules.insights import repository
from app.modules.insights.schemas import (
    CategoryRow,
    ChangeRow,
    Changes,
    NewProduct,
    ProductPerformance,
    ProductRow,
    SlotFigures,
    TrendRow,
    Trends,
)
from app.modules.insights.statistics import surviving, trend_of
from app.modules.inventory import ledger
from app.modules.inventory import repository as inventory
from app.modules.organizations.service import list_branches
from app.modules.reporting import repository as reporting
from app.modules.reporting.service import scope_of, visible_branches

WEEKS = 12
MIN_WEEKS = 8
# A reliable but tiny change is not worth acting on.
MIN_CHANGE = 0.15
MIN_ACTIVE_WEEKS = 6
SIGNIFICANT = 0.05
SHARE = Decimal("0.0001")


def _share(part: Decimal, whole: Decimal) -> Decimal | None:
    return (part / whole).quantize(SHARE) if whole > 0 else None


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _row(
    label: str,
    values: list[Decimal],
    is_real: bool,
    variant_id: uuid.UUID | None = None,
    unit: str | None = None,
) -> TrendRow:
    change = trend_of([float(value) for value in values]).change
    direction = "steady"
    if is_real and change is not None and abs(change) >= MIN_CHANGE:
        direction = "rising" if change > 0 else "falling"
    return TrendRow(
        variant_id=variant_id,
        label=label,
        unit=unit,
        direction=direction,
        change=Decimal(str(round(change, 4))) if change is not None else None,
        weeks=values,
    )


def trends(ctx: Context, branch_id: uuid.UUID | None = None) -> Trends:
    branches = visible_branches(ctx, branch_id)
    today = ledger.today(ctx)
    this_week = _monday(today)
    long_ago = scope_of(ctx, today - timedelta(days=365 * 3), today, branches)
    zone = ctx.timezone.key
    by_day: dict[date, tuple[Decimal, int]] = defaultdict(lambda: (ZERO, 0))
    for day, _, net, count in repository.daily_sales(ctx.db, long_ago, zone):
        net_before, count_before = by_day[day]
        by_day[day] = (net_before + net, count_before + count)

    recent = scope_of(ctx, this_week - timedelta(weeks=WEEKS), today, branches)
    slots = [
        SlotFigures(weekday=int(weekday), hour=int(hour), sales=sales, sale_count=count)
        for weekday, hour, sales, count in repository.by_weekday_and_hour(ctx.db, recent, zone)
    ]
    first = min(by_day, default=today)
    # The first week usually started part-way through, so counting begins with the next Monday.
    first_full = first if first.weekday() == 0 else _monday(first) + timedelta(weeks=1)
    start = max(first_full, this_week - timedelta(weeks=WEEKS))
    weeks = max((this_week - start).days // 7, 0)
    result = Trends(
        first_week=start if weeks else None,
        weeks=weeks,
        reason=None,
        business=[],
        products=[],
        products_checked=0,
        emerging=[],
        slots=slots,
        weekly_pattern=None,
        yearly_pattern=_yearly_pattern(by_day, today),
    )
    if weeks < MIN_WEEKS:
        result.reason = f"Trends need {MIN_WEEKS} full weeks of sales. There are {weeks} so far."
        return result

    mondays = [start + timedelta(weeks=week) for week in range(weeks)]
    sales, counts = [], []
    for monday in mondays:
        week = [by_day[monday + timedelta(days=day)] for day in range(7)]
        sales.append(sum((net for net, _ in week), ZERO))
        counts.append(Decimal(sum(count for _, count in week)))
    sizes = [
        round_money(net / count, ctx.currency) if count else ZERO
        for net, count in zip(sales, counts, strict=True)
    ]
    result.business = [
        _row(label, values, trend_of([float(v) for v in values]).p_value < SIGNIFICANT)
        for label, values in (
            ("Sales", sales),
            ("Number of sales", counts),
            ("Average sale", sizes),
        )
    ]
    result.weekly_pattern = _has_weekly_pattern(by_day, mondays)
    _add_products(ctx, result, branches, mondays)
    return result


def _add_products(
    ctx: Context, result: Trends, branches: Iterable[uuid.UUID] | None, mondays: list[date]
) -> None:
    scope = scope_of(ctx, mondays[0], mondays[-1] + timedelta(days=6), branches)
    weekly: dict[uuid.UUID, dict[date, Decimal]] = defaultdict(dict)
    for week, variant_id, quantity in repository.weekly_products(ctx.db, scope, ctx.timezone.key):
        weekly[variant_id][week] = quantity
    items = repository.items(ctx.db, ctx.organization_id)
    sold = repository.first_and_last_sales(ctx.db, ctx.organization_id, branches)
    checked = []
    for variant_id, found in weekly.items():
        first_day = sold[variant_id][0].astimezone(ctx.timezone).date()
        label, unit, _ = items[variant_id]
        values = [max(found.get(monday, ZERO), ZERO) for monday in mondays]
        if first_day <= mondays[0] and sum(value > 0 for value in values) >= MIN_ACTIVE_WEEKS:
            checked.append((variant_id, label, unit, values))
        elif first_day >= mondays[-1] - timedelta(weeks=7):
            latest, before = sum(values[-2:], ZERO), sum(values[-4:-2], ZERO)
            if before > 0 and latest > before and all(value > 0 for value in values[-4:]):
                result.emerging.append(
                    NewProduct(
                        variant_id=variant_id,
                        label=label,
                        unit=unit,
                        first_sold_on=first_day,
                        last_two_weeks=latest,
                        two_weeks_before=before,
                    )
                )
    real = surviving([trend_of([float(v) for v in row[3]]).p_value for row in checked])
    rows = [
        _row(label, values, is_real, variant_id, unit)
        for (variant_id, label, unit, values), is_real in zip(checked, real, strict=True)
    ]
    result.products_checked = len(rows)
    result.products = sorted(
        (row for row in rows if row.direction != "steady"),
        key=lambda row: abs(row.change or ZERO),
        reverse=True,
    )
    result.emerging.sort(key=lambda row: row.last_two_weeks - row.two_weeks_before, reverse=True)


def _has_weekly_pattern(by_day: dict[date, tuple[Decimal, int]], mondays: list[date]) -> bool:
    """Kruskal-Wallis test: do some weekdays reliably sell more than others?"""
    from scipy.stats import kruskal

    groups = [
        [float(by_day[monday + timedelta(days=day)][0]) for monday in mondays] for day in range(7)
    ]
    if len({value for group in groups for value in group}) < 2:
        return False
    return bool(kruskal(*groups).pvalue < 0.01)


def _yearly_pattern(by_day: dict[date, tuple[Decimal, int]], today: date) -> list[Decimal] | None:
    """Each month's average share of its year. One year alone could simply be growth."""
    if not by_day:
        return None
    end = today.replace(day=1)
    start = end.replace(year=end.year - 2)
    if min(by_day) > start:
        return None
    months: dict[tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
    totals = [ZERO, ZERO]
    for day, (net, _) in by_day.items():
        if start <= day < end:
            year = 0 if day < end.replace(year=end.year - 1) else 1
            months[year, day.month] += net
            totals[year] += net
    if min(totals) <= 0:
        return None
    return [
        ((months[0, month] / totals[0] + months[1, month] / totals[1]) / 2).quantize(SHARE)
        for month in range(1, 13)
    ]


def _changes(before: dict[str, Decimal], after: dict[str, Decimal]) -> list[ChangeRow]:
    rows = [
        ChangeRow(
            name=name,
            before=before.get(name, ZERO),
            after=after.get(name, ZERO),
            change=after.get(name, ZERO) - before.get(name, ZERO),
        )
        for name in before.keys() | after.keys()
    ]
    return sorted(rows, key=lambda row: (row.change, row.name))


def changes(
    ctx: Context,
    since: date,
    until: date,
    branch_id: uuid.UUID | None = None,
    previous_since: date | None = None,
    previous_until: date | None = None,
) -> Changes:
    """Where a rise or fall in sales came from. Every part adds up to the whole."""
    branches = visible_branches(ctx, branch_id)
    if previous_since is None or previous_until is None:
        length = until - since + timedelta(days=1)
        previous_since, previous_until = since - length, until - length
    now = scope_of(ctx, since, until, branches)
    then = scope_of(ctx, previous_since, previous_until, branches)
    sales, _, count = reporting.totals(ctx.db, now)
    old_sales, _, old_count = reporting.totals(ctx.db, then)
    old_size = old_sales / old_count if old_count else ZERO
    from_count = round_money((count - old_count) * old_size, ctx.currency)

    def branch_sales(scope: reporting.Scope) -> dict[str, Decimal]:
        return {row[1]: row[2] for row in reporting.by_branch(ctx.db, scope)}

    def category_sales(scope: reporting.Scope) -> dict[str, Decimal]:
        return {row[0] or "No category": row[2] for row in repository.by_category(ctx.db, scope)}

    items = repository.items(ctx.db, ctx.organization_id)
    old_products = {row[0]: row[2] for row in repository.product_totals(ctx.db, then)}
    products = {row[0]: row[2] for row in repository.product_totals(ctx.db, now)}
    moved = sorted(
        (
            ChangeRow(
                name=items[found][0],
                before=old_products.get(found, ZERO),
                after=products.get(found, ZERO),
                change=products.get(found, ZERO) - old_products.get(found, ZERO),
            )
            for found in products.keys() | old_products.keys()
        ),
        key=lambda row: row.change,
    )
    shown = [b.id for b in list_branches(ctx) if branches is None or b.id in branches]
    available: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for found in shown:
        for variant, _, _, sellable, _ in inventory.stock_levels(
            ctx.db,
            ctx.organization_id,
            found,
            ledger.today(ctx),
            variant_ids=set(old_products) or {ctx.organization_id},
        ):
            available[variant.id] += sellable
    empty = [
        found
        for found in sorted(old_products, key=lambda item: old_products[item], reverse=True)
        if items[found][2] and available[found] <= 0
    ]
    return Changes(
        since=since,
        until=until,
        previous_since=previous_since,
        previous_until=previous_until,
        sales=sales,
        previous_sales=old_sales,
        change=sales - old_sales,
        change_share=_share(sales - old_sales, old_sales),
        sale_count=count,
        previous_sale_count=old_count,
        from_sale_count=from_count,
        from_sale_size=sales - old_sales - from_count,
        branches=_changes(branch_sales(then), branch_sales(now)),
        categories=_changes(category_sales(then), category_sales(now)),
        products_down=[row for row in moved if row.change < 0][:10],
        products_up=[row for row in reversed(moved) if row.change > 0][:10],
        out_of_stock=[items[found][0] for found in empty[:10]],
    )


def product_performance(
    ctx: Context, since: date, until: date, branch_id: uuid.UUID | None = None
) -> ProductPerformance:
    scope = scope_of(ctx, since, until, visible_branches(ctx, branch_id))
    items = repository.items(ctx.db, ctx.organization_id)
    totals = repository.product_totals(ctx.db, scope)
    whole = sum((row[2] for row in totals), ZERO)
    return ProductPerformance(
        products=sorted(
            (
                ProductRow(
                    variant_id=variant_id,
                    label=items[variant_id][0],
                    unit=items[variant_id][1],
                    quantity=quantity,
                    sales=sales,
                    gross_profit=profit,
                    margin=_share(profit, sales),
                    share_of_sales=_share(sales, whole),
                )
                for variant_id, quantity, sales, profit in totals
            ),
            key=lambda row: row.sales,
            reverse=True,
        ),
        categories=[
            CategoryRow(
                name=name or "No category",
                quantity=quantity,
                sales=sales,
                gross_profit=profit,
                margin=_share(profit, sales),
            )
            for name, quantity, sales, profit in repository.by_category(ctx.db, scope)
        ],
    )
