import uuid
from datetime import date, datetime
from decimal import Decimal

from app.core.schemas import Output
from app.modules.accounting.reports import Amount


class Figures(Output):
    """The headline figures of a period. Money is without tax."""

    sales: Decimal
    sale_count: int
    average_sale: Decimal | None
    gross_profit: Decimal
    # As a share of sales.
    gross_margin: Decimal | None
    expenses: Decimal | None
    net_profit: Decimal | None


class TrendPoint(Output):
    start: datetime
    sales: Decimal
    gross_profit: Decimal
    sale_count: int


class BranchFigures(Output):
    branch_id: uuid.UUID
    name: str
    sales: Decimal
    gross_profit: Decimal
    sale_count: int


class ProductFigures(Output):
    variant_id: uuid.UUID
    label: str
    quantity: Decimal
    unit: str
    sales: Decimal
    gross_profit: Decimal


class MethodFigures(Output):
    method: str
    amount: Decimal


class RightNow(Output):
    """Where the business stands at this moment, whatever period is shown."""

    # Money and debts belong to the whole business, so they are empty for a single branch.
    cash: list[Amount] | None
    owed_by_customers: Decimal | None
    owed_to_suppliers: Decimal | None
    stock_value: Decimal
    low_stock_items: int
    expired_batches: int
    expired_value: Decimal
    expiring_batches: int
    expiring_value: Decimal


class Dashboard(Output):
    since: date
    until: date
    previous_since: date
    previous_until: date
    figures: Figures
    previous: Figures
    # "hour" for one day, otherwise "day" or "month".
    trend_step: str
    trend: list[TrendPoint]
    branches: list[BranchFigures]
    top_products: list[ProductFigures]
    payment_methods: list[MethodFigures]
    now: RightNow


class TaxRow(Output):
    tax_code_id: uuid.UUID
    name: str
    kind: str
    rate: Decimal
    net: Decimal
    tax: Decimal


class TaxReport(Output):
    since: date
    until: date
    sales: list[TaxRow]
    collected: Decimal
    paid_on_purchases: Decimal
    difference: Decimal


class StaffActivity(Output):
    user_id: uuid.UUID
    full_name: str
    sale_count: int
    sales: Decimal
    discounts: Decimal
    return_count: int
    returns: Decimal
    till_difference: Decimal
