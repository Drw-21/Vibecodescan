"""How customers behave as groups. What a named person bought is never part of the answer."""

import statistics
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.core.context import Context
from app.core.money import ZERO, round_money
from app.core.permissions import Permission
from app.modules.insights import repository
from app.modules.insights.schemas import (
    Cohort,
    CustomerInsights,
    PairRow,
    Segment,
    SlippingCustomer,
)
from app.modules.inventory import ledger
from app.modules.pharmacy.repository import restricted
from app.modules.reporting.repository import Scope
from app.modules.reporting.service import scope_of, visible_branches

# Smaller groups are left out, because a group of one or two is a person.
SMALLEST_GROUP = 5
NEW_DAYS = 30
LOST_DAYS = 180
MIN_VISITS = 3
MIN_KNOWN_DAYS = 90
PAIR_DAYS = 90
COHORT_MONTHS = 6
SHARE = Decimal("0.0001")


def _group(first: date, last: date, visits: int, today: date) -> str:
    quiet = (today - last).days
    if quiet > LOST_DAYS:
        return "lost"
    if (today - first).days <= NEW_DAYS:
        return "new"
    if visits == 1:
        return "one_time"
    usual = (last - first).days / (visits - 1)
    if visits >= MIN_VISITS and quiet > max(2 * usual, 14):
        return "slipping"
    return "regular"


def customer_insights(ctx: Context, branch_id: uuid.UUID | None = None) -> CustomerInsights:
    branches = visible_branches(ctx, branch_id)
    today, zone = ledger.today(ctx), ctx.timezone.key
    rows = repository.customer_histories(ctx.db, ctx.organization_id, branches, zone)
    recent = scope_of(ctx, today - timedelta(days=PAIR_DAYS), today, branches)
    sales, named = repository.known_customer_share(ctx.db, recent)

    groups: dict[str, list[tuple[Decimal, Decimal | None]]] = defaultdict(list)
    slipping = []
    gaps = []
    for customer_id, name, first, last, visits, net, profit in rows:
        group = _group(first, last, visits, today)
        known_days = (today - first).days
        yearly = None
        if visits >= MIN_VISITS and known_days >= MIN_KNOWN_DAYS and group == "regular":
            yearly = profit * 365 / known_days
        groups[group].append((net, yearly))
        if visits > 1:
            usual = Decimal((last - first).days) / (visits - 1)
            gaps.append(usual)
            if group == "slipping":
                slipping.append(
                    SlippingCustomer(
                        customer_id=customer_id,
                        name=name,
                        last_bought_on=last,
                        usual_days_between=usual.quantize(Decimal("0.1")),
                        days_since=(today - last).days,
                    )
                )
    enough = len(rows) >= SMALLEST_GROUP
    return CustomerInsights(
        known_customers=len(rows),
        known_share=(Decimal(named) / sales).quantize(SHARE) if sales else None,
        repeat_share=(Decimal(len(gaps)) / len(rows)).quantize(SHARE) if enough else None,
        days_between_purchases=statistics.median(gaps).quantize(Decimal("0.1"))
        if len(gaps) >= SMALLEST_GROUP
        else None,
        segments=[
            _segment(ctx, name, groups[name])
            for name in ("regular", "new", "one_time", "slipping", "lost")
            if len(groups[name]) >= SMALLEST_GROUP
        ],
        cohorts=_cohorts(ctx, rows, branches, today),
        # Names are shown only to people who may open the customer list anyway.
        slipping=sorted(slipping, key=lambda row: row.days_since)[:50]
        if ctx.can(Permission.CUSTOMERS_VIEW)
        else [],
        pairs=_pairs(ctx, recent),
        smallest_group=SMALLEST_GROUP,
    )


def _segment(ctx: Context, name: str, members: list[tuple[Decimal, Decimal | None]]) -> Segment:
    yearly = [value for _, value in members if value is not None]
    return Segment(
        name=name,
        customers=len(members),
        sales=sum((net for net, _ in members), ZERO),
        yearly_profit=round_money(sum(yearly, ZERO) / len(yearly), ctx.currency)
        if len(yearly) >= SMALLEST_GROUP
        else None,
    )


def _next_month(month: date) -> date:
    return (month.replace(day=1) + timedelta(days=32)).replace(day=1)


def _cohorts(
    ctx: Context, rows: list[Any], branches: frozenset[uuid.UUID] | None, today: date
) -> list[Cohort]:
    """Of the customers who first bought in a month, how many came back in each later month."""
    this_month = today.replace(day=1)
    months = [this_month]
    while len(months) <= COHORT_MONTHS:
        months.insert(0, (months[0] - timedelta(days=1)).replace(day=1))
    months.pop()
    joined: dict[date, set[uuid.UUID]] = defaultdict(set)
    for customer_id, _, first, *_ in rows:
        joined[first.replace(day=1)].add(customer_id)
    active: dict[date, set[uuid.UUID]] = defaultdict(set)
    scope = scope_of(ctx, months[0], today, branches)
    for customer_id, month in repository.active_months(ctx.db, scope, ctx.timezone.key):
        active[month].add(customer_id)
    cohorts = []
    for month in months:
        members = joined[month]
        if len(members) < SMALLEST_GROUP:
            continue
        returned = []
        later = _next_month(month)
        # The present month is not finished, so it would look worse than it is.
        while later < this_month:
            share = Decimal(len(members & active[later])) / len(members)
            returned.append(share.quantize(SHARE))
            later = _next_month(later)
        cohorts.append(Cohort(month=month, customers=len(members), returned=returned))
    return cohorts


def _pairs(ctx: Context, scope: Scope) -> list[PairRow]:
    # Prescription and controlled medicines are never part of buying patterns.
    hidden = {variant_id for variant_id, _ in restricted(ctx.db, ctx.organization_id)}
    sales, rows = repository.bought_together(ctx.db, scope, hidden, SMALLEST_GROUP, 200)
    items = repository.items(ctx.db, ctx.organization_id)
    pairs = [
        PairRow(
            first=items[first][0],
            second=items[second][0],
            sales=together,
            lift=(Decimal(together) * sales / (one * two)).quantize(Decimal("0.01")),
        )
        for first, second, together, one, two in rows
    ]
    return [pair for pair in pairs if pair.lift >= Decimal("1.2")][:20]
