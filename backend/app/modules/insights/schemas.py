import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import Field

from app.core.schemas import Input, Output


class DayForecast(Output):
    day: date
    value: Decimal
    low: Decimal
    high: Decimal


class ForecastOutput(Output):
    subject: str
    branch_id: uuid.UUID | None
    horizon: int
    made_at: datetime
    data_from: date | None
    data_until: date
    # Why there is no forecast. When set, every figure below is empty.
    reason: str | None
    total: Decimal | None
    low: Decimal | None
    high: Decimal | None
    days: list[DayForecast]
    model: str | None
    model_version: str
    # True when no model beat a simple average or last week's figures.
    is_simple: bool | None
    checks: int | None
    # Average daily miss as a share of sales, on a recent period the method had not seen.
    error: Decimal | None
    simple_error: Decimal | None


class ForecastRecord(Output):
    """How past forecasts compared with what really happened."""

    subject: str
    branch_id: uuid.UUID | None
    horizon: int
    compared: int
    # How often the real figure was inside the likely range. About 0.8 is right.
    inside_range: Decimal
    average_error: Decimal | None
    is_drifting: bool


class Forecasts(Output):
    refreshed_at: datetime | None
    is_refreshing: bool
    forecasts: list[ForecastOutput]
    record: list[ForecastRecord]


class StockAdvice(Output):
    variant_id: uuid.UUID
    label: str
    unit: str
    sellable: Decimal
    on_order: Decimal
    # What the figures below are based on: "forecast", "average" or "none".
    basis: str
    daily_demand: Decimal | None
    days_left: Decimal | None
    lead_days: Decimal
    # Where the delivery time comes from: "measured", "promised" or "assumed".
    lead_basis: str
    supplier_id: uuid.UUID | None
    supplier_name: str | None
    # "out", "high", "medium", "low" or "unknown".
    risk: str
    suggested_order: Decimal
    last_sold_on: date | None
    # "moving", "slow", "dead" or "new".
    movement: str
    stock_value: Decimal
    excess_quantity: Decimal
    excess_value: Decimal
    # Expected to expire before it can be sold.
    expiry_quantity: Decimal
    expiry_value: Decimal


class StockInsights(Output):
    branch_id: uuid.UUID
    cover_days: int
    items: list[StockAdvice]
    stock_value: Decimal
    excess_value: Decimal
    dead_value: Decimal
    expiry_value: Decimal
    # How many times the present stock was sold over the last year. None before 90 days of sales.
    turnover: Decimal | None


class TrendRow(Output):
    variant_id: uuid.UUID | None
    label: str
    unit: str | None
    # "rising", "falling" or "steady".
    direction: str
    # Change over the period as a share of its start.
    change: Decimal | None
    weeks: list[Decimal]


class NewProduct(Output):
    variant_id: uuid.UUID
    label: str
    unit: str
    first_sold_on: date
    last_two_weeks: Decimal
    two_weeks_before: Decimal


class SlotFigures(Output):
    # 1 is Monday.
    weekday: int
    hour: int
    sales: Decimal
    sale_count: int


class Trends(Output):
    first_week: date | None
    weeks: int
    # Why trends cannot be judged yet.
    reason: str | None
    business: list[TrendRow]
    products: list[TrendRow]
    products_checked: int
    emerging: list[NewProduct]
    slots: list[SlotFigures]
    # Whether some weekdays are reliably busier. None before eight full weeks.
    weekly_pattern: bool | None
    # Average share of a year's sales in each month. Needs two full years.
    yearly_pattern: list[Decimal] | None


class ChangeRow(Output):
    name: str
    before: Decimal
    after: Decimal
    change: Decimal


class Changes(Output):
    since: date
    until: date
    previous_since: date
    previous_until: date
    sales: Decimal
    previous_sales: Decimal
    change: Decimal
    change_share: Decimal | None
    sale_count: int
    previous_sale_count: int
    # How much of the change comes from the number of sales, and how much from their size.
    from_sale_count: Decimal
    from_sale_size: Decimal
    branches: list[ChangeRow]
    categories: list[ChangeRow]
    products_down: list[ChangeRow]
    products_up: list[ChangeRow]
    # Items that sold before and have nothing left to sell now.
    out_of_stock: list[str]


class ProductRow(Output):
    variant_id: uuid.UUID
    label: str
    unit: str
    quantity: Decimal
    sales: Decimal
    gross_profit: Decimal
    margin: Decimal | None
    share_of_sales: Decimal | None


class CategoryRow(Output):
    name: str
    quantity: Decimal
    sales: Decimal
    gross_profit: Decimal
    margin: Decimal | None


class ProductPerformance(Output):
    products: list[ProductRow]
    categories: list[CategoryRow]


class Segment(Output):
    # "new", "one_time", "regular", "slipping" or "lost".
    name: str
    customers: int
    sales: Decimal
    # What an average customer of this group brings in a year at the present pace. An estimate.
    yearly_profit: Decimal | None


class Cohort(Output):
    month: date
    customers: int
    # Share of them who bought again in each following month.
    returned: list[Decimal]


class SlippingCustomer(Output):
    customer_id: uuid.UUID
    name: str
    last_bought_on: date
    usual_days_between: Decimal
    days_since: int


class PairRow(Output):
    first: str
    second: str
    sales: int
    # How many times more often than chance.
    lift: Decimal


class CustomerInsights(Output):
    known_customers: int
    # Share of the last 90 days' sales with a named customer.
    known_share: Decimal | None
    repeat_share: Decimal | None
    days_between_purchases: Decimal | None
    segments: list[Segment]
    cohorts: list[Cohort]
    slipping: list[SlippingCustomer]
    pairs: list[PairRow]
    smallest_group: int


class AnomalyOutput(Output):
    id: uuid.UUID
    kind: str
    branch_id: uuid.UUID | None
    happened_on: date
    title: str
    measure: str
    value: Decimal
    usual: Decimal
    usual_low: Decimal
    usual_high: Decimal
    records: list[dict[str, Any]]
    status: str
    note: str | None
    reviewed_at: datetime | None


class AnomalyReview(Input):
    status: Literal["explained", "problem"]
    note: str = Field(min_length=3, max_length=2000)
