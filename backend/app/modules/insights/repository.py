import uuid
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, and_, cast, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.modules.accounting.models import Account, JournalEntry, JournalLine
from app.modules.accounting.reports import CASH_ACCOUNTS
from app.modules.catalog.models import Category, Product, Variant
from app.modules.customers.models import Customer
from app.modules.expenses.models import Expense
from app.modules.insights.models import Anomaly, ForecastRun
from app.modules.inventory.models import Batch, StockBalance, StockCost, StockMovement
from app.modules.purchasing.models import GoodsReceipt, GoodsReceiptLine, Supplier
from app.modules.reporting.repository import Scope
from app.modules.sales.facts import line_facts, sale_facts
from app.modules.sales.models import Sale, SaleLine, SaleReturn


def local_day(moment: Any, timezone: str) -> Any:
    return cast(func.timezone(timezone, moment), Date)


def _with_product(query: Any, organization_id: uuid.UUID, variant_id: Any) -> Any:
    return query.join(
        Variant, (Variant.organization_id == organization_id) & (Variant.id == variant_id)
    ).join(
        Product,
        (Product.organization_id == Variant.organization_id) & (Product.id == Variant.product_id),
    )


# ---- Sales ----


def daily_sales(db: Session, scope: Scope, timezone: str) -> list[Any]:
    """Day, branch, net sales and number of sales."""
    facts = sale_facts(scope.organization_id).c
    day = local_day(facts.occurred_at, timezone)
    query = scope.limit(
        select(day, facts.branch_id, func.sum(facts.net), func.sum(facts.sales)), facts
    )
    return list(db.execute(query.group_by(day, facts.branch_id)))


def daily_demand(db: Session, scope: Scope, timezone: str) -> list[Any]:
    """Day, branch, variant and quantity sold less returned."""
    facts = line_facts(scope.organization_id).c
    day = local_day(facts.occurred_at, timezone)
    query = scope.limit(
        select(day, facts.branch_id, facts.variant_id, func.sum(facts.quantity)), facts
    )
    return list(db.execute(query.group_by(day, facts.branch_id, facts.variant_id)))


def weekly_products(db: Session, scope: Scope, timezone: str) -> list[Any]:
    """Week start, variant and quantity."""
    facts = line_facts(scope.organization_id).c
    week = cast(func.date_trunc("week", func.timezone(timezone, facts.occurred_at)), Date)
    query = scope.limit(select(week, facts.variant_id, func.sum(facts.quantity)), facts)
    return list(db.execute(query.group_by(week, facts.variant_id)))


def by_weekday_and_hour(db: Session, scope: Scope, timezone: str) -> list[Any]:
    facts = sale_facts(scope.organization_id).c
    local = func.timezone(timezone, facts.occurred_at)
    weekday, hour = func.extract("isodow", local), func.extract("hour", local)
    query = scope.limit(select(weekday, hour, func.sum(facts.net), func.sum(facts.sales)), facts)
    return list(db.execute(query.group_by(weekday, hour)))


def by_category(db: Session, scope: Scope) -> list[Any]:
    """Category name, quantity, net sales and gross profit."""
    table = line_facts(scope.organization_id)
    facts = table.c
    query = _with_product(
        select(
            Category.name,
            func.sum(facts.quantity),
            func.sum(facts.net).label("net"),
            func.sum(facts.net - facts.cost),
        ).select_from(table),
        scope.organization_id,
        facts.variant_id,
    ).outerjoin(
        Category,
        (Category.organization_id == Product.organization_id)
        & (Category.id == Product.category_id),
    )
    query = scope.limit(query, facts)
    return list(db.execute(query.group_by(Category.name).order_by(func.sum(facts.net).desc())))


def product_totals(db: Session, scope: Scope) -> list[Any]:
    """Variant, quantity, net sales and gross profit of everything sold."""
    facts = line_facts(scope.organization_id).c
    query = scope.limit(
        select(
            facts.variant_id,
            func.sum(facts.quantity),
            func.sum(facts.net),
            func.sum(facts.net - facts.cost),
        ),
        facts,
    )
    return list(db.execute(query.group_by(facts.variant_id)))


def items(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, tuple[str, str, bool]]:
    """Label, unit, and whether it is physical goods."""
    rows = db.execute(
        select(Variant.id, Product.name, Variant.name, Variant.unit, Product.kind)
        .join(
            Product,
            (Product.organization_id == Variant.organization_id)
            & (Product.id == Variant.product_id),
        )
        .where(Variant.organization_id == organization_id)
    )
    return {
        found: (" ".join(filter(None, [product, variant])), unit, kind == "goods")
        for found, product, variant, unit, kind in rows
    }


def first_and_last_sales(
    db: Session, organization_id: uuid.UUID, branch_ids: Iterable[uuid.UUID] | None
) -> dict[uuid.UUID, tuple[datetime, datetime]]:
    query = (
        select(SaleLine.variant_id, func.min(Sale.occurred_at), func.max(Sale.occurred_at))
        .join(
            Sale, (Sale.organization_id == SaleLine.organization_id) & (Sale.id == SaleLine.sale_id)
        )
        .where(SaleLine.organization_id == organization_id)
        .group_by(SaleLine.variant_id)
    )
    if branch_ids is not None:
        query = query.where(Sale.branch_id.in_(list(branch_ids)))
    return {found: (first, last) for found, first, last in db.execute(query)}


def daily_cash(db: Session, organization_id: uuid.UUID) -> list[Any]:
    """Day and net change of cash, bank and mobile money. Opening balances are left out."""
    rows = db.execute(
        select(JournalEntry.entry_date, func.sum(JournalLine.debit - JournalLine.credit))
        .join(
            JournalEntry,
            (JournalEntry.organization_id == JournalLine.organization_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .join(
            Account,
            (Account.organization_id == JournalLine.organization_id)
            & (Account.id == JournalLine.account_id),
        )
        .where(
            JournalLine.organization_id == organization_id,
            Account.system_key.in_(CASH_ACCOUNTS),
            JournalEntry.source_type != "manual",
        )
        .group_by(JournalEntry.entry_date)
    )
    return list(rows)


# ---- Stock ----


def daily_stock_change(db: Session, organization_id: uuid.UUID, timezone: str) -> list[Any]:
    day = local_day(StockMovement.occurred_at, timezone)
    return list(
        db.execute(
            select(
                day,
                StockMovement.branch_id,
                StockMovement.variant_id,
                func.sum(StockMovement.quantity),
            )
            .where(StockMovement.organization_id == organization_id)
            .group_by(day, StockMovement.branch_id, StockMovement.variant_id)
        )
    )


def first_stocked(
    db: Session, organization_id: uuid.UUID, branch_id: uuid.UUID
) -> dict[uuid.UUID, datetime]:
    rows = db.execute(
        select(StockMovement.variant_id, func.min(StockMovement.occurred_at))
        .where(
            StockMovement.organization_id == organization_id, StockMovement.branch_id == branch_id
        )
        .group_by(StockMovement.variant_id)
    )
    return dict(rows.tuples().all())


def usable_batches(
    db: Session, organization_id: uuid.UUID, branch_id: uuid.UUID, day: date
) -> list[Any]:
    """Variant, expiry date and quantity of batches that can still be sold, soonest first."""
    return list(
        db.execute(
            select(StockBalance.variant_id, Batch.expiry_date, StockBalance.quantity)
            .join(
                Batch,
                (Batch.organization_id == StockBalance.organization_id)
                & (Batch.id == StockBalance.batch_id),
            )
            .where(
                StockBalance.organization_id == organization_id,
                StockBalance.branch_id == branch_id,
                StockBalance.quantity > 0,
                Batch.status == "ok",
                Batch.expiry_date >= day,
            )
            .order_by(Batch.expiry_date)
        )
    )


def last_suppliers(
    db: Session, organization_id: uuid.UUID
) -> dict[uuid.UUID, tuple[uuid.UUID, str, int | None]]:
    """Who delivered each item most recently, and the delivery time they promise."""
    rows = db.execute(
        select(GoodsReceiptLine.variant_id, Supplier.id, Supplier.name, Supplier.lead_days)
        .distinct(GoodsReceiptLine.variant_id)
        .join(
            GoodsReceipt,
            (GoodsReceipt.organization_id == GoodsReceiptLine.organization_id)
            & (GoodsReceipt.id == GoodsReceiptLine.receipt_id),
        )
        .join(
            Supplier,
            (Supplier.organization_id == GoodsReceipt.organization_id)
            & (Supplier.id == GoodsReceipt.supplier_id),
        )
        .where(GoodsReceiptLine.organization_id == organization_id)
        .order_by(GoodsReceiptLine.variant_id, GoodsReceiptLine.id.desc())
    )
    return {found: (supplier, name, days) for found, supplier, name, days in rows}


def stock_worth(
    db: Session, organization_id: uuid.UUID, branch_ids: Iterable[uuid.UUID] | None
) -> dict[uuid.UUID, tuple[Decimal, Decimal]]:
    """Quantity and value in stock of each item."""
    query = (
        select(StockCost.variant_id, func.sum(StockCost.quantity), func.sum(StockCost.value))
        .where(StockCost.organization_id == organization_id)
        .group_by(StockCost.variant_id)
    )
    if branch_ids is not None:
        query = query.where(StockCost.branch_id.in_(list(branch_ids)))
    return {found: (quantity, value) for found, quantity, value in db.execute(query)}


# ---- Customers ----


def customer_histories(
    db: Session, organization_id: uuid.UUID, branch_ids: Iterable[uuid.UUID] | None, timezone: str
) -> list[Any]:
    """Customer, name, first and last day, days with a purchase, net sales and gross profit."""
    facts = sale_facts(organization_id).c
    day = local_day(facts.occurred_at, timezone)
    bought = facts.sales == 1
    query = (
        select(
            Customer.id,
            Customer.name,
            func.min(day).filter(bought),
            func.max(day).filter(bought),
            func.count(day.distinct()).filter(bought),
            func.sum(facts.net),
            func.sum(facts.net - facts.cost),
        )
        .join(
            Customer,
            (Customer.organization_id == organization_id) & (Customer.id == facts.customer_id),
        )
        .where(Customer.erased_at.is_(None))
        .group_by(Customer.id)
        .having(func.count().filter(bought) > 0)
    )
    if branch_ids is not None:
        query = query.where(facts.branch_id.in_(list(branch_ids)))
    return list(db.execute(query))


def active_months(db: Session, scope: Scope, timezone: str) -> list[tuple[uuid.UUID, date]]:
    month = cast(func.date_trunc("month", func.timezone(timezone, Sale.occurred_at)), Date)
    query = select(Sale.customer_id, month).where(
        Sale.organization_id == scope.organization_id, Sale.customer_id.is_not(None)
    )
    rows = db.execute(scope.limit(query, Sale).distinct())
    return [(customer, start) for customer, start in rows]


def known_customer_share(db: Session, scope: Scope) -> tuple[int, int]:
    query = select(func.count(), func.count(Sale.customer_id)).where(
        Sale.organization_id == scope.organization_id
    )
    row = db.execute(scope.limit(query, Sale)).one()
    return row[0], row[1]


def bought_together(
    db: Session,
    scope: Scope,
    hidden: set[uuid.UUID],
    minimum: int,
    limit: int,
) -> tuple[int, list[Any]]:
    """How many sales there were, and the pairs of items found together most often."""
    baskets = (
        select(SaleLine.sale_id, SaleLine.variant_id)
        .join(
            Sale, (Sale.organization_id == SaleLine.organization_id) & (Sale.id == SaleLine.sale_id)
        )
        .where(SaleLine.organization_id == scope.organization_id)
    )
    if hidden:
        baskets = baskets.where(SaleLine.variant_id.not_in(hidden))
    basket = scope.limit(baskets, Sale).distinct().cte("baskets")
    sales = db.scalar(select(func.count(basket.c.sale_id.distinct()))) or 0
    single = (
        select(basket.c.variant_id, func.count().label("sales"))
        .group_by(basket.c.variant_id)
        .cte("single")
    )
    left, right = aliased(basket), aliased(basket)
    left_sales, right_sales = aliased(single), aliased(single)
    together = func.count()
    rows = db.execute(
        select(
            left.c.variant_id,
            right.c.variant_id,
            together,
            left_sales.c.sales,
            right_sales.c.sales,
        )
        .join(
            right, and_(left.c.sale_id == right.c.sale_id, left.c.variant_id < right.c.variant_id)
        )
        .join(left_sales, left_sales.c.variant_id == left.c.variant_id)
        .join(right_sales, right_sales.c.variant_id == right.c.variant_id)
        .group_by(left.c.variant_id, right.c.variant_id, left_sales.c.sales, right_sales.c.sales)
        .having(together >= minimum)
        .order_by(together.desc())
        .limit(limit)
    )
    return sales, list(rows)


# ---- Records behind unusual figures ----


def sales_on(db: Session, scope: Scope, limit: int) -> list[Sale]:
    query = select(Sale).where(Sale.organization_id == scope.organization_id)
    return list(db.scalars(scope.limit(query, Sale).order_by(Sale.total.desc()).limit(limit)))


def returns_in(db: Session, scope: Scope) -> list[tuple[SaleReturn, str]]:
    query = (
        select(SaleReturn, Sale.number)
        .join(
            Sale,
            (Sale.organization_id == SaleReturn.organization_id) & (Sale.id == SaleReturn.sale_id),
        )
        .where(SaleReturn.organization_id == scope.organization_id)
        .order_by(SaleReturn.total.desc())
    )
    return [(item, number) for item, number in db.execute(scope.limit(query, SaleReturn))]


def approved_expenses(
    db: Session, organization_id: uuid.UUID, since: date
) -> list[tuple[Expense, str]]:
    rows = db.execute(
        select(Expense, Account.name)
        .join(
            Account,
            (Account.organization_id == Expense.organization_id)
            & (Account.id == Expense.account_id),
        )
        .where(
            Expense.organization_id == organization_id,
            Expense.status == "approved",
            Expense.spent_on >= since,
        )
        .order_by(Expense.spent_on, Expense.id)
    )
    return [(expense, name) for expense, name in rows]


def stock_losses(db: Session, organization_id: uuid.UUID, since: datetime) -> list[Any]:
    """Each adjustment or count that removed stock: source, branch, moment, value, items."""
    return list(
        db.execute(
            select(
                StockMovement.source_id,
                StockMovement.branch_id,
                func.min(StockMovement.occurred_at),
                -func.sum(StockMovement.value),
                func.array_agg(StockMovement.variant_id.distinct()),
            )
            .where(
                StockMovement.organization_id == organization_id,
                StockMovement.source_type == "stock_adjustment",
                StockMovement.occurred_at >= since,
            )
            .group_by(StockMovement.source_id, StockMovement.branch_id)
            .having(func.sum(StockMovement.value) < 0)
            .order_by(func.min(StockMovement.occurred_at))
        )
    )


def supplier_costs(db: Session, organization_id: uuid.UUID, since: datetime) -> list[Any]:
    """Delivered items in time order, with the cost of the smallest unit."""
    return list(
        db.execute(
            select(
                GoodsReceiptLine.variant_id,
                GoodsReceiptLine.label,
                GoodsReceipt.id,
                GoodsReceipt.number,
                GoodsReceipt.branch_id,
                GoodsReceipt.received_at,
                (GoodsReceiptLine.unit_cost / GoodsReceiptLine.units).label("cost"),
                Supplier.name,
            )
            .join(
                GoodsReceipt,
                (GoodsReceipt.organization_id == GoodsReceiptLine.organization_id)
                & (GoodsReceipt.id == GoodsReceiptLine.receipt_id),
            )
            .join(
                Supplier,
                (Supplier.organization_id == GoodsReceipt.organization_id)
                & (Supplier.id == GoodsReceipt.supplier_id),
            )
            .where(
                GoodsReceiptLine.organization_id == organization_id,
                GoodsReceipt.received_at >= since,
            )
            .order_by(GoodsReceiptLine.id)
        )
    )


# ---- Saved results ----


def latest_runs(
    db: Session,
    organization_id: uuid.UUID,
    subjects: Iterable[str],
    *,
    since: date | None = None,
) -> list[ForecastRun]:
    """The newest forecast for each subject, branch, item and number of days."""
    query = (
        select(ForecastRun)
        .distinct(
            ForecastRun.subject, ForecastRun.branch_id, ForecastRun.variant_id, ForecastRun.horizon
        )
        .where(
            ForecastRun.organization_id == organization_id,
            ForecastRun.subject.in_(list(subjects)),
        )
        .order_by(
            ForecastRun.subject,
            ForecastRun.branch_id,
            ForecastRun.variant_id,
            ForecastRun.horizon,
            ForecastRun.data_until.desc(),
            ForecastRun.id.desc(),
        )
    )
    if since is not None:
        query = query.where(ForecastRun.data_until >= since)
    return list(db.scalars(query))


def finished_unscored(db: Session, organization_id: uuid.UUID, last_day: date) -> list[ForecastRun]:
    return list(
        db.scalars(
            select(ForecastRun).where(
                ForecastRun.organization_id == organization_id,
                ForecastRun.status == "ready",
                ForecastRun.scored_at.is_(None),
                ForecastRun.data_until + ForecastRun.horizon <= last_day,
            )
        )
    )


def scored_runs(db: Session, organization_id: uuid.UUID, since: date) -> list[ForecastRun]:
    return list(
        db.scalars(
            select(ForecastRun)
            .where(
                ForecastRun.organization_id == organization_id,
                ForecastRun.subject != "demand",
                ForecastRun.actual.is_not(None),
                ForecastRun.data_until >= since,
            )
            .order_by(ForecastRun.data_until.desc())
        )
    )


def anomalies(
    db: Session,
    organization_id: uuid.UUID,
    branch_ids: Iterable[uuid.UUID] | None,
    *,
    status: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[Anomaly]:
    query = select(Anomaly).where(Anomaly.organization_id == organization_id)
    if branch_ids is not None:
        query = query.where(Anomaly.branch_id.in_(list(branch_ids)))
    if status == "open":
        query = query.where(Anomaly.status == "open")
    elif status == "reviewed":
        query = query.where(or_(Anomaly.status == "explained", Anomaly.status == "problem"))
    if cursor:
        query = query.where(Anomaly.id < cursor)
    return list(db.scalars(query.order_by(Anomaly.id.desc()).limit(limit)))
