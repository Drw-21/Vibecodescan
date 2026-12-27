"""The only things the analyst can do: read-only lookups, each with the asker's own permissions.

There is no tool that changes anything, and each lookup runs in a read-only transaction, so the
database itself would refuse a change. Customer names and staff names are never included.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.core.context import Context
from app.core.errors import AppError, NotFound
from app.core.permissions import Permission
from app.core.schemas import Input
from app.modules.accounting import reports
from app.modules.insights import anomalies, customers, forecasts, stock, trends
from app.modules.insights.schemas import StockAdvice
from app.modules.inventory import ledger
from app.modules.organizations.models import Branch
from app.modules.organizations.service import list_branches
from app.modules.reporting import service as reporting

MOST_ROWS = 25


def branches_of(ctx: Context) -> list[Branch]:
    return [
        branch
        for branch in list_branches(ctx)
        if ctx.branch_ids is None or branch.id in ctx.branch_ids
    ]


class BranchInput(Input):
    branch: str | None = Field(
        default=None, description="Exact branch name. Leave out for the whole business."
    )


class PeriodInput(BranchInput):
    since: date = Field(description="First day, as YYYY-MM-DD.")
    until: date = Field(description="Last day, included.")


class ProductsInput(PeriodInput):
    order: Literal["most_sold", "least_sold", "most_profitable", "least_profitable"] = "most_sold"
    limit: int = Field(default=10, ge=1, le=MOST_ROWS)


class StockInput(BranchInput):
    show: Literal["reorder", "running_out", "excess", "not_sold", "expiring"]
    days: int = Field(default=30, ge=1, le=365, description='For "not_sold": days without a sale.')
    limit: int = Field(default=15, ge=1, le=MOST_ROWS)


def _branch_id(ctx: Context, name: str | None) -> Any:
    if name is None:
        return None
    for branch in branches_of(ctx):
        if branch.name.casefold() == name.casefold():
            return branch.id
    raise NotFound(f"There is no branch called {name}.")


def _overview(ctx: Context, data: PeriodInput) -> Any:
    board = reporting.dashboard(ctx, data.since, data.until, _branch_id(ctx, data.branch))
    return board.model_dump(exclude={"trend", "trend_step", "top_products"})


def _changes(ctx: Context, data: PeriodInput) -> Any:
    return trends.changes(ctx, data.since, data.until, _branch_id(ctx, data.branch))


def _products(ctx: Context, data: ProductsInput) -> Any:
    found = trends.product_performance(ctx, data.since, data.until, _branch_id(ctx, data.branch))
    by_profit = data.order.endswith("profitable")
    rows = sorted(
        found.products,
        key=lambda row: row.gross_profit if by_profit else row.sales,
        reverse=data.order.startswith("most"),
    )
    return {
        "products_sold": len(rows),
        "products": rows[: data.limit],
        "categories": found.categories[:MOST_ROWS],
    }


def _trends(ctx: Context, data: BranchInput) -> Any:
    found = trends.trends(ctx, _branch_id(ctx, data.branch))
    return {
        "first_week": found.first_week,
        "weeks": found.weeks,
        "why_no_trends": found.reason,
        "business": found.business,
        "products_with_a_reliable_trend": found.products[:MOST_ROWS],
        "products_checked": found.products_checked,
        "new_products_gaining": found.emerging[:10],
    }


def _stock(ctx: Context, data: StockInput) -> Any:
    today = ledger.today(ctx)

    def idle(item: StockAdvice) -> bool:
        return item.last_sold_on is None or (today - item.last_sold_on).days >= data.days

    tests: dict[str, Callable[[StockAdvice], bool]] = {
        "reorder": lambda item: item.suggested_order > 0,
        "running_out": lambda item: item.risk in {"out", "high"},
        "excess": lambda item: item.excess_quantity > 0,
        "not_sold": lambda item: item.sellable > 0 and idle(item),
        "expiring": lambda item: item.expiry_quantity > 0,
    }
    wanted = _branch_id(ctx, data.branch)
    result = []
    for branch in branches_of(ctx):
        if wanted is not None and branch.id != wanted:
            continue
        rows = [row for row in stock.stock_insights(ctx, branch.id).items if tests[data.show](row)]
        result.append(
            {"branch": branch.name, "items_found": len(rows), "items": rows[: data.limit]}
        )
    return result


def _forecasts(ctx: Context, data: BranchInput) -> Any:
    wanted = _branch_id(ctx, data.branch)
    names = {branch.id: branch.name for branch in branches_of(ctx)}
    return [
        {"branch": names.get(item.branch_id) if item.branch_id else "Whole business"}
        | item.model_dump(exclude={"days", "branch_id", "model_version"})
        for item in forecasts.list_forecasts(ctx)
        if item.branch_id == wanted
    ]


def _anomalies(ctx: Context, data: BranchInput) -> Any:
    page = anomalies.list_anomalies(ctx, _branch_id(ctx, data.branch), "open", None, 20)
    return [item.model_dump(exclude={"records", "note", "status"}) for item in page.items]


def _customers(ctx: Context, data: BranchInput) -> Any:
    found = customers.customer_insights(ctx, _branch_id(ctx, data.branch))
    return found.model_dump(exclude={"slipping"})


def _profit(ctx: Context, data: PeriodInput) -> Any:
    reporting.check_period(data.since, data.until)
    branch = _branch_id(ctx, data.branch)
    return reports.profit_and_loss(ctx, data.since, data.until, branch)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input: type[Input]
    permission: Permission
    run: Callable[[Context, Any], Any]


TOOLS = [
    Tool(
        "sales_overview",
        "Sales, gross profit, expenses, net profit, number of sales and average sale for a "
        "period, beside the same figures for the period of equal length just before it. Also "
        "sales by branch and payment method, and present cash, debts and stock value.",
        PeriodInput,
        Permission.REPORTS_VIEW,
        _overview,
    ),
    Tool(
        "explain_sales_change",
        "Why sales rose or fell against the period of equal length just before: how much came "
        "from the number of sales and how much from their size, and which branches, categories "
        "and products moved. Also items that sold before and are now out of stock.",
        PeriodInput,
        Permission.INSIGHTS_VIEW,
        _changes,
    ),
    Tool(
        "product_sales",
        "Quantity, sales, gross profit and margin of products and categories in a period.",
        ProductsInput,
        Permission.INSIGHTS_VIEW,
        _products,
    ),
    Tool(
        "trends",
        "Which figures and products have been reliably rising or falling over the last weeks, "
        "tested so that ordinary ups and downs are not reported.",
        BranchInput,
        Permission.INSIGHTS_VIEW,
        _trends,
    ),
    Tool(
        "stock_advice",
        "Items to reorder with suggested quantities, items running out, stock beyond half a "
        "year of demand, items not sold for a number of days, or stock likely to expire unsold.",
        StockInput,
        Permission.INSIGHTS_VIEW,
        _stock,
    ),
    Tool(
        "forecasts",
        "Expected sales and cash for the next 7, 28 and 84 days with their likely range and past "
        "accuracy, or the reason there is no forecast yet.",
        BranchInput,
        Permission.INSIGHTS_VIEW,
        _forecasts,
    ),
    Tool(
        "unusual_figures",
        "Figures outside their usual range that nobody has reviewed yet.",
        BranchInput,
        Permission.INSIGHTS_VIEW,
        _anomalies,
    ),
    Tool(
        "customer_groups",
        "How customers behave as groups: repeat purchases, groups, and items bought together.",
        BranchInput,
        Permission.INSIGHTS_VIEW,
        _customers,
    ),
    Tool(
        "profit_and_loss",
        "The profit and loss statement of a period, with every expense account.",
        PeriodInput,
        Permission.ACCOUNTING_VIEW,
        _profit,
    ),
]


def available(ctx: Context) -> list[Tool]:
    return [tool for tool in TOOLS if ctx.can(tool.permission)]


def describe(tools: list[Tool]) -> list[dict[str, Any]]:
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "input_schema": tool.input.model_json_schema(),
        }
        for tool in tools
    ]


def _plain(value: Any) -> Any:
    """Short, exact text: 5400.0000 becomes 5400. IDs are left out."""
    if isinstance(value, BaseModel):
        value = value.model_dump()
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items() if not key.endswith("_id")}
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, date):
        return value.isoformat()
    return value


def use(ctx: Context, name: str, arguments: Any) -> tuple[Any, bool]:
    """Run one lookup. Returns the result and whether it worked."""
    tool = next((item for item in available(ctx) if item.name == name), None)
    if tool is None:
        return {"error": "This lookup does not exist or the person may not use it."}, False
    try:
        data = tool.input.model_validate_json(json.dumps(arguments))
        return _plain(tool.run(ctx, data)), True
    except ValidationError as error:
        problems = [f"{item['loc']}: {item['msg']}" for item in error.errors()]
        return {"error": "Wrong input. " + "; ".join(problems)}, False
    except AppError as error:
        return {"error": str(error)}, False
