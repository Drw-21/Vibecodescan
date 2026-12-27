import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from app.core.context import Context
from app.core.errors import RuleViolation
from app.core.money import ZERO, round_money
from app.modules.accounting import chart, reports
from app.modules.accounting import service as accounting
from app.modules.inventory import ledger
from app.modules.inventory import repository as stock
from app.modules.inventory.service import stock_value
from app.modules.members.service import list_members
from app.modules.organizations.service import list_branches
from app.modules.reporting import repository
from app.modules.reporting.repository import Scope
from app.modules.reporting.schemas import (
    BranchFigures,
    Dashboard,
    Figures,
    MethodFigures,
    ProductFigures,
    RightNow,
    StaffActivity,
    TaxReport,
    TaxRow,
    TrendPoint,
)

LONGEST_PERIOD_DAYS = 366 * 3
EXPIRING_DAYS = 90


def check_period(since: date, until: date) -> None:
    if until < since:
        raise RuleViolation("The end date is before the start date.")
    if (until - since).days > LONGEST_PERIOD_DAYS:
        raise RuleViolation("Choose a period of at most three years.")


def visible_branches(ctx: Context, branch_id: uuid.UUID | None) -> frozenset[uuid.UUID] | None:
    """The branches to report on. None means the whole business."""
    if branch_id is None:
        return ctx.branch_ids
    ctx.require_branch(branch_id)
    return frozenset({branch_id})


def scope_of(ctx: Context, since: date, until: date, branches: Iterable[uuid.UUID] | None) -> Scope:
    check_period(since, until)
    return Scope(
        ctx.organization_id,
        branches,
        datetime.combine(since, time(0), ctx.timezone),
        datetime.combine(until + timedelta(days=1), time(0), ctx.timezone),
    )


def _figures(ctx: Context, scope: Scope, since: date, until: date) -> Figures:
    sales, cost, count = repository.totals(ctx.db, scope)
    gross = sales - cost
    expenses = net_profit = None
    # Expenses may belong to no branch, so profit after expenses is for one branch or everything.
    if scope.branch_ids is None or len(scope.branch_ids) == 1:
        branch = scope.branch_ids[0] if scope.branch_ids else None
        statement = reports.profit_and_loss(ctx, since, until, branch)
        # The accounts also hold stock losses and price differences, so they decide the profit.
        gross = statement.gross_profit
        expenses, net_profit = statement.total_expenses, statement.net_profit
    return Figures(
        sales=sales,
        sale_count=count,
        average_sale=round_money(sales / count, ctx.currency) if count else None,
        gross_profit=gross,
        gross_margin=(gross / sales).quantize(Decimal("0.0001")) if sales > 0 else None,
        expenses=expenses,
        net_profit=net_profit,
    )


def _trend(ctx: Context, scope: Scope, step: str) -> list[TrendPoint]:
    """Every hour, day or month of the period, including those without a sale."""
    found = {
        start: (sales, profit, count)
        for start, sales, profit, count in repository.trend(ctx.db, scope, step, ctx.timezone.key)
    }
    points = []
    moment = scope.start
    end = min(scope.end, datetime.now(UTC))
    while moment < end:
        key = moment.astimezone(UTC)
        sales, profit, count = found.get(key, (ZERO, ZERO, 0))
        points.append(TrendPoint(start=key, sales=sales, gross_profit=profit, sale_count=count))
        local = moment.astimezone(ctx.timezone)
        if step == "hour":
            moment = (key + timedelta(hours=1)).astimezone(ctx.timezone)
        elif step == "day":
            moment = datetime.combine(local.date() + timedelta(days=1), time(0), ctx.timezone)
        else:
            following = (local.date().replace(day=1) + timedelta(days=32)).replace(day=1)
            moment = datetime.combine(following, time(0), ctx.timezone)
    return points


def right_now(ctx: Context, branch_id: uuid.UUID | None = None) -> RightNow:
    branches = visible_branches(ctx, branch_id)
    day = ledger.today(ctx)
    everything = branches is None
    ids = [branch.id for branch in list_branches(ctx) if branches is None or branch.id in branches]
    expired, expired_value, expiring, expiring_value = repository.batch_exposure(
        ctx.db, ctx.organization_id, branches, day, day + timedelta(days=EXPIRING_DAYS)
    )
    return RightNow(
        cash=reports.cash_position(ctx) if everything else None,
        owed_by_customers=accounting.balance_of(ctx, chart.RECEIVABLE) if everything else None,
        owed_to_suppliers=-accounting.balance_of(ctx, chart.PAYABLE) if everything else None,
        stock_value=sum((stock_value(ctx, item) for item in ids), ZERO),
        low_stock_items=sum(
            len(stock.stock_levels(ctx.db, ctx.organization_id, item, day, low_only=True))
            for item in ids
        ),
        expired_batches=expired,
        expired_value=round_money(expired_value, ctx.currency),
        expiring_batches=expiring,
        expiring_value=round_money(expiring_value, ctx.currency),
    )


def top_products(
    ctx: Context, since: date, until: date, branch_id: uuid.UUID | None = None, limit: int = 10
) -> list[ProductFigures]:
    scope = scope_of(ctx, since, until, visible_branches(ctx, branch_id))
    return [
        ProductFigures(
            variant_id=variant.id,
            label=" ".join(filter(None, [product.name, variant.name])),
            quantity=quantity,
            unit=variant.unit,
            sales=sales,
            gross_profit=profit,
        )
        for variant, product, quantity, sales, profit in repository.by_product(ctx.db, scope, limit)
    ]


def dashboard(
    ctx: Context, since: date, until: date, branch_id: uuid.UUID | None = None
) -> Dashboard:
    branches = visible_branches(ctx, branch_id)
    scope = scope_of(ctx, since, until, branches)
    length = until - since + timedelta(days=1)
    earlier = (since - length, until - length)
    step = "hour" if length.days == 1 else "day" if length.days <= 92 else "month"
    return Dashboard(
        since=since,
        until=until,
        previous_since=earlier[0],
        previous_until=earlier[1],
        figures=_figures(ctx, scope, since, until),
        previous=_figures(ctx, scope_of(ctx, *earlier, branches), *earlier),
        trend_step=step,
        trend=_trend(ctx, scope, step),
        branches=[
            BranchFigures(
                branch_id=found, name=name, sales=sales, gross_profit=profit, sale_count=count
            )
            for found, name, sales, profit, count in repository.by_branch(ctx.db, scope)
        ],
        top_products=top_products(ctx, since, until, branch_id),
        payment_methods=[
            MethodFigures(method=method, amount=amount)
            for method, amount in repository.by_method(ctx.db, scope)
        ],
        now=right_now(ctx, branch_id),
    )


def tax_report(ctx: Context, since: date, until: date) -> TaxReport:
    scope = scope_of(ctx, since, until, None)
    rows = [
        TaxRow(tax_code_id=code.id, name=code.name, kind=code.kind, rate=rate, net=net, tax=tax)
        for code, rate, net, tax in repository.by_tax(ctx.db, scope)
    ]
    collected = sum((row.tax for row in rows), ZERO)
    paid = accounting.balance_of(ctx, chart.INPUT_TAX, since=since, until=until)
    return TaxReport(
        since=since,
        until=until,
        sales=rows,
        collected=collected,
        paid_on_purchases=paid,
        difference=collected - paid,
    )


def staff_activity(
    ctx: Context, since: date, until: date, branch_id: uuid.UUID | None = None
) -> list[StaffActivity]:
    scope = scope_of(ctx, since, until, visible_branches(ctx, branch_id))
    names = {member.user_id: member.full_name for member in list_members(ctx)}
    differences = repository.till_differences(ctx.db, scope)
    sold = {row[0]: row[1:] for row in repository.by_person(ctx.db, scope)}
    rows = []
    for person in sold.keys() | differences.keys():
        count, sales, discounts, return_count, returns = sold.get(person, (0, ZERO, ZERO, 0, ZERO))
        rows.append(
            StaffActivity(
                user_id=person,
                full_name=names.get(person, "Former member"),
                sale_count=count,
                sales=sales,
                discounts=discounts,
                return_count=return_count,
                returns=returns,
                till_difference=differences.get(person, ZERO),
            )
        )
    return sorted(rows, key=lambda row: row.sales, reverse=True)
