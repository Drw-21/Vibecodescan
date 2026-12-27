"""Financial statements, always added up from the journal."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from app.core.context import Context
from app.core.money import ZERO
from app.core.schemas import Output
from app.modules.accounting import chart
from app.modules.accounting import service as accounting
from app.modules.accounting.models import Account, JournalEntry, JournalLine
from app.modules.accounting.service import balances
from app.modules.organizations.service import get_organization

CASH_ACCOUNTS = {
    chart.CASH,
    chart.BANK,
    chart.MOBILE_MONEY_MTN,
    chart.MOBILE_MONEY_AIRTEL,
    chart.CARD_CLEARING,
}
COST_ACCOUNTS = {chart.COST_OF_SALES, chart.STOCK_VARIANCE, chart.PURCHASE_VARIANCE}
# How the money of everyday records is described in the cash flow statement.
CASH_SOURCES = {
    "sale": "Received from customers",
    "sale_return": "Received from customers",
    "customer_payment": "Received from customers",
    "supplier_payment": "Paid to suppliers",
    "supplier_payment_cancelled": "Paid to suppliers",
    "expense": "Paid for expenses",
    "expense_cancelled": "Paid for expenses",
    "shift": "Till differences",
}


class Amount(Output):
    account_id: uuid.UUID | None
    code: str
    name: str
    amount: Decimal


class ProfitAndLoss(Output):
    since: date
    until: date
    sales: list[Amount]
    total_sales: Decimal
    cost_of_sales: list[Amount]
    gross_profit: Decimal
    other_income: list[Amount]
    expenses: list[Amount]
    total_expenses: Decimal
    net_profit: Decimal


class BalanceSheet(Output):
    day: date
    assets: list[Amount]
    total_assets: Decimal
    liabilities: list[Amount]
    total_liabilities: Decimal
    equity: list[Amount]
    total_equity: Decimal


class TrialBalanceRow(Output):
    account_id: uuid.UUID
    code: str
    name: str
    debit: Decimal
    credit: Decimal


class TrialBalance(Output):
    day: date
    rows: list[TrialBalanceRow]
    total: Decimal


class CashFlowLine(Output):
    name: str
    amount: Decimal


class CashFlow(Output):
    since: date
    until: date
    opening: Decimal
    operating: list[CashFlowLine]
    investing: list[CashFlowLine]
    financing: list[CashFlowLine]
    change: Decimal
    closing: Decimal


class LedgerLine(Output):
    id: uuid.UUID
    entry_id: uuid.UUID
    entry_date: date
    description: str
    reference: str | None
    debit: Decimal
    credit: Decimal
    balance: Decimal


class Ledger(Output):
    account_id: uuid.UUID
    opening: Decimal
    lines: list[LedgerLine]
    has_more: bool


def _amounts(
    accounts: Iterable[Account], totals: dict[uuid.UUID, tuple[Decimal, Decimal]], sign: int
) -> list[Amount]:
    """Accounts with a balance. ``sign`` is 1 where debits add, and -1 where credits add."""
    rows = []
    for account in accounts:
        dr, cr = totals.get(account.id, (ZERO, ZERO))
        if dr != cr:
            amount = (dr - cr) * sign
            rows.append(
                Amount(account_id=account.id, code=account.code, name=account.name, amount=amount)
            )
    return rows


def _sum(rows: Iterable[Amount]) -> Decimal:
    return sum((row.amount for row in rows), ZERO)


def profit_and_loss(
    ctx: Context, since: date, until: date, branch_id: uuid.UUID | None = None
) -> ProfitAndLoss:
    accounts = accounting.list_accounts(ctx)
    totals = balances(ctx, since=since, until=until, branch_id=branch_id)
    income = [item for item in accounts if item.type == "income"]
    spending = [item for item in accounts if item.type == "expense"]
    sales = _amounts([item for item in income if item.system_key == chart.SALES], totals, -1)
    other = _amounts([item for item in income if item.system_key != chart.SALES], totals, -1)
    cost = _amounts([item for item in spending if item.system_key in COST_ACCOUNTS], totals, 1)
    expenses = _amounts(
        [item for item in spending if item.system_key not in COST_ACCOUNTS], totals, 1
    )
    gross = _sum(sales) - _sum(cost)
    return ProfitAndLoss(
        since=since,
        until=until,
        sales=sales,
        total_sales=_sum(sales),
        cost_of_sales=cost,
        gross_profit=gross,
        other_income=other,
        expenses=expenses,
        total_expenses=_sum(expenses),
        net_profit=gross + _sum(other) - _sum(expenses),
    )


def fiscal_year_start(ctx: Context, day: date) -> date:
    month = get_organization(ctx).fiscal_year_start_month
    return date(day.year if day.month >= month else day.year - 1, month, 1)


def balance_sheet(ctx: Context, day: date) -> BalanceSheet:
    accounts = accounting.list_accounts(ctx)
    totals = balances(ctx, until=day)
    year_start = fiscal_year_start(ctx, day)
    earlier = balances(ctx, until=year_start - timedelta(days=1))

    def profit(source: dict[uuid.UUID, tuple[Decimal, Decimal]]) -> Decimal:
        rows = [item for item in accounts if item.type in {"income", "expense"}]
        return _sum(_amounts(rows, source, -1))

    assets = _amounts([item for item in accounts if item.type == "asset"], totals, 1)
    liabilities = _amounts([item for item in accounts if item.type == "liability"], totals, -1)
    equity = _amounts([item for item in accounts if item.type == "equity"], totals, -1)
    before = profit(earlier)
    for name, amount in (
        ("Profit from earlier years", before),
        ("Profit this year", profit(totals) - before),
    ):
        if amount:
            equity.append(Amount(account_id=None, code="", name=name, amount=amount))
    return BalanceSheet(
        day=day,
        assets=assets,
        total_assets=_sum(assets),
        liabilities=liabilities,
        total_liabilities=_sum(liabilities),
        equity=equity,
        total_equity=_sum(equity),
    )


def trial_balance(ctx: Context, day: date) -> TrialBalance:
    totals = balances(ctx, until=day)
    rows = []
    for account in accounting.list_accounts(ctx):
        dr, cr = totals.get(account.id, (ZERO, ZERO))
        if dr != cr:
            rows.append(
                TrialBalanceRow(
                    account_id=account.id,
                    code=account.code,
                    name=account.name,
                    debit=max(dr - cr, ZERO),
                    credit=max(cr - dr, ZERO),
                )
            )
    return TrialBalance(day=day, rows=rows, total=sum((row.debit for row in rows), ZERO))


def cash_position(
    ctx: Context, day: date | None = None, branch_id: uuid.UUID | None = None
) -> list[Amount]:
    accounts = [item for item in accounting.list_accounts(ctx) if item.system_key in CASH_ACCOUNTS]
    return _amounts(accounts, balances(ctx, until=day, branch_id=branch_id), 1)


def cash_flow(ctx: Context, since: date, until: date) -> CashFlow:
    """Money in and out. Every entry balances, so the other side of each entry that touches cash
    says exactly where the cash came from or went."""
    cash_ids = [
        item.id for item in accounting.list_accounts(ctx) if item.system_key in CASH_ACCOUNTS
    ]
    this_org = JournalLine.organization_id == ctx.organization_id
    touching_cash = select(JournalLine.entry_id).where(
        this_org, JournalLine.account_id.in_(cash_ids)
    )
    rows = ctx.db.execute(
        select(
            Account.type,
            Account.is_long_term,
            Account.name,
            JournalEntry.source_type,
            func.sum(JournalLine.credit - JournalLine.debit),
        )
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
            this_org,
            JournalLine.account_id.not_in(cash_ids),
            JournalLine.entry_id.in_(touching_cash),
            JournalEntry.entry_date.between(since, until),
        )
        .group_by(Account.type, Account.is_long_term, Account.name, JournalEntry.source_type)
    )
    groups: dict[str, dict[str, Decimal]] = {
        "operating": defaultdict(lambda: ZERO),
        "investing": defaultdict(lambda: ZERO),
        "financing": defaultdict(lambda: ZERO),
    }
    for kind, long_term, name, source, amount in rows:
        if kind == "equity" or (kind == "liability" and long_term):
            groups["financing"][name] += amount
        elif kind == "asset" and long_term:
            groups["investing"][name] += amount
        else:
            groups["operating"][CASH_SOURCES.get(source, "Other")] += amount
    lines = {
        group: [CashFlowLine(name=name, amount=amount) for name, amount in found.items() if amount]
        for group, found in groups.items()
    }
    opening = _sum(cash_position(ctx, since - timedelta(days=1)))
    change = sum((line.amount for group in lines.values() for line in group), ZERO)
    closing = _sum(cash_position(ctx, until))
    if opening + change != closing:
        raise RuntimeError("The cash flow does not match the cash accounts")
    return CashFlow(
        since=since, until=until, opening=opening, change=change, closing=closing, **lines
    )


def ledger(
    ctx: Context,
    account_id: uuid.UUID,
    since: date,
    until: date,
    *,
    offset: int = 0,
    limit: int = 200,
) -> Ledger:
    """Every line of one account, oldest first, with the balance after each."""
    accounting.get_account(ctx, account_id)
    dr, cr = balances(ctx, until=since - timedelta(days=1)).get(account_id, (ZERO, ZERO))
    opening = dr - cr
    order: Any = (JournalEntry.entry_date, JournalLine.id)
    running = func.sum(JournalLine.debit - JournalLine.credit).over(order_by=order)
    rows = ctx.db.execute(
        select(JournalLine, JournalEntry, running)
        .join(
            JournalEntry,
            (JournalEntry.organization_id == JournalLine.organization_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            JournalLine.organization_id == ctx.organization_id,
            JournalLine.account_id == account_id,
            JournalEntry.entry_date.between(since, until),
        )
        .order_by(*order)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return Ledger(
        account_id=account_id,
        opening=opening,
        lines=[
            LedgerLine(
                id=line.id,
                entry_id=entry.id,
                entry_date=entry.entry_date,
                description=line.memo or entry.description,
                reference=entry.reference,
                debit=line.debit,
                credit=line.credit,
                balance=opening + balance,
            )
            for line, entry, balance in rows[:limit]
        ],
        has_more=len(rows) > limit,
    )
