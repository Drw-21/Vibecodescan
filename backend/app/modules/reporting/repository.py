import uuid
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.modules.catalog.models import Product, Variant
from app.modules.inventory.models import Batch, StockBalance, StockCost
from app.modules.organizations.models import Branch
from app.modules.payments.models import Payment, Shift
from app.modules.sales.facts import line_facts, sale_facts
from app.modules.taxes.models import TaxCode


class Scope:
    """Which organization, branches and moment in time a report covers."""

    def __init__(
        self,
        organization_id: uuid.UUID,
        branch_ids: Iterable[uuid.UUID] | None,
        start: datetime,
        end: datetime,
    ) -> None:
        self.organization_id = organization_id
        self.branch_ids = None if branch_ids is None else list(branch_ids)
        self.start = start
        self.end = end

    def limit(self, query: Any, columns: Any) -> Any:
        query = query.where(columns.occurred_at >= self.start, columns.occurred_at < self.end)
        if self.branch_ids is not None:
            query = query.where(columns.branch_id.in_(self.branch_ids))
        return query


def totals(db: Session, scope: Scope) -> tuple[Decimal, Decimal, int]:
    """Net sales, cost and number of sales."""
    facts = sale_facts(scope.organization_id).c
    row = db.execute(
        scope.limit(
            select(
                func.coalesce(func.sum(facts.net), 0),
                func.coalesce(func.sum(facts.cost), 0),
                func.coalesce(func.sum(facts.sales), 0),
            ),
            facts,
        )
    ).one()
    return row[0], row[1], row[2]


def trend(db: Session, scope: Scope, step: str, timezone: str) -> list[Any]:
    facts = sale_facts(scope.organization_id).c
    bucket = func.date_trunc(step, facts.occurred_at, timezone)
    query = scope.limit(
        select(
            bucket, func.sum(facts.net), func.sum(facts.net - facts.cost), func.sum(facts.sales)
        ),
        facts,
    )
    return list(db.execute(query.group_by(bucket).order_by(bucket)))


def by_branch(db: Session, scope: Scope) -> list[Any]:
    facts = sale_facts(scope.organization_id).c
    query = scope.limit(
        select(
            facts.branch_id,
            Branch.name,
            func.sum(facts.net),
            func.sum(facts.net - facts.cost),
            func.sum(facts.sales),
        ).join(
            Branch,
            (Branch.organization_id == scope.organization_id) & (Branch.id == facts.branch_id),
        ),
        facts,
    )
    return list(
        db.execute(
            query.group_by(facts.branch_id, Branch.name).order_by(func.sum(facts.net).desc())
        )
    )


def by_product(db: Session, scope: Scope, limit: int) -> list[Any]:
    facts = line_facts(scope.organization_id).c
    query = scope.limit(
        select(
            Variant,
            Product,
            func.sum(facts.quantity),
            func.sum(facts.net),
            func.sum(facts.net - facts.cost),
        )
        .join(
            Variant,
            (Variant.organization_id == scope.organization_id) & (Variant.id == facts.variant_id),
        )
        .join(
            Product,
            (Product.organization_id == Variant.organization_id)
            & (Product.id == Variant.product_id),
        ),
        facts,
    )
    return list(
        db.execute(
            query.group_by(Variant.id, Product.id).order_by(func.sum(facts.net).desc()).limit(limit)
        )
    )


def by_method(db: Session, scope: Scope) -> list[Any]:
    """How sales were paid, less what was given back."""
    query = scope.limit(
        select(Payment.method, func.sum(Payment.amount)).where(
            Payment.organization_id == scope.organization_id,
            Payment.source_type.in_(["sale", "sale_return"]),
        ),
        Payment,
    )
    return list(
        db.execute(query.group_by(Payment.method).order_by(func.sum(Payment.amount).desc()))
    )


def by_tax(db: Session, scope: Scope) -> list[Any]:
    facts = line_facts(scope.organization_id).c
    query = scope.limit(
        select(TaxCode, facts.tax_rate, func.sum(facts.net), func.sum(facts.tax)).join(
            TaxCode,
            (TaxCode.organization_id == scope.organization_id) & (TaxCode.id == facts.tax_code_id),
        ),
        facts,
    )
    return list(
        db.execute(
            query.group_by(TaxCode.id, facts.tax_rate).order_by(TaxCode.name, facts.tax_rate)
        )
    )


def by_person(db: Session, scope: Scope) -> list[Any]:
    facts = sale_facts(scope.organization_id).c
    sold = facts.sales == 1
    query = scope.limit(
        select(
            facts.created_by,
            func.sum(facts.sales),
            func.sum(case((sold, facts.total), else_=0)),
            func.sum(facts.discount),
            func.sum(facts.returns),
            func.sum(case((sold, 0), else_=-facts.total)),
        ).where(facts.created_by.is_not(None)),
        facts,
    )
    return list(db.execute(query.group_by(facts.created_by)))


def till_differences(db: Session, scope: Scope) -> dict[uuid.UUID, Decimal]:
    query = select(Shift.opened_by, func.sum(Shift.counted_cash - Shift.expected_cash)).where(
        Shift.organization_id == scope.organization_id,
        Shift.closed_at >= scope.start,
        Shift.closed_at < scope.end,
        Shift.opened_by.is_not(None),
    )
    if scope.branch_ids is not None:
        query = query.where(Shift.branch_id.in_(scope.branch_ids))
    rows = db.execute(query.group_by(Shift.opened_by))
    return {person: amount or Decimal(0) for person, amount in rows if person}


def batch_exposure(
    db: Session,
    organization_id: uuid.UUID,
    branch_ids: Iterable[uuid.UUID] | None,
    today: date,
    until: date,
) -> tuple[int, Decimal, int, Decimal]:
    """Batches in stock that expired, or expire by ``until``: how many, and at what cost."""
    value = StockBalance.quantity * StockCost.value / func.nullif(StockCost.quantity, 0)
    expired = Batch.expiry_date < today
    query = (
        select(
            func.count().filter(expired),
            func.coalesce(func.sum(value).filter(expired), 0),
            func.count().filter(~expired),
            func.coalesce(func.sum(value).filter(~expired), 0),
        )
        .select_from(StockBalance)
        .join(
            Batch,
            (Batch.organization_id == StockBalance.organization_id)
            & (Batch.id == StockBalance.batch_id),
        )
        .join(
            StockCost,
            (StockCost.organization_id == StockBalance.organization_id)
            & (StockCost.branch_id == StockBalance.branch_id)
            & (StockCost.variant_id == StockBalance.variant_id),
        )
        .where(
            StockBalance.organization_id == organization_id,
            StockBalance.quantity > 0,
            Batch.expiry_date <= until,
        )
    )
    if branch_ids is not None:
        query = query.where(StockBalance.branch_id.in_(list(branch_ids)))
    row = db.execute(query).one()
    return row[0], row[1], row[2], row[3]
