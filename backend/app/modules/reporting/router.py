import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.modules.accounting import reports
from app.modules.accounting.reports import (
    BalanceSheet,
    CashFlow,
    Ledger,
    ProfitAndLoss,
    TrialBalance,
)
from app.modules.reporting import service
from app.modules.reporting.schemas import Dashboard, StaffActivity, TaxReport

router = APIRouter(prefix="/organizations/{organization_id}/reports", tags=["Reports"])
REPORTS = Permission.REPORTS_VIEW
ACCOUNTS = Permission.ACCOUNTING_VIEW


@router.get("/dashboard")
def read_dashboard(
    since: date, until: date, ctx: Context = allowed(REPORTS), branch_id: uuid.UUID | None = None
) -> Dashboard:
    return service.dashboard(ctx, since, until, branch_id)


@router.get("/staff-activity")
def read_staff_activity(
    since: date,
    until: date,
    ctx: Context = allowed(Permission.EMPLOYEES_VIEW),
    branch_id: uuid.UUID | None = None,
) -> list[StaffActivity]:
    return service.staff_activity(ctx, since, until, branch_id)


@router.get("/tax")
def read_tax(since: date, until: date, ctx: Context = allowed(ACCOUNTS)) -> TaxReport:
    return service.tax_report(ctx, since, until)


@router.get("/profit-and-loss")
def read_profit_and_loss(
    since: date, until: date, ctx: Context = allowed(ACCOUNTS), branch_id: uuid.UUID | None = None
) -> ProfitAndLoss:
    service.check_period(since, until)
    return reports.profit_and_loss(ctx, since, until, branch_id)


@router.get("/balance-sheet")
def read_balance_sheet(day: date, ctx: Context = allowed(ACCOUNTS)) -> BalanceSheet:
    return reports.balance_sheet(ctx, day)


@router.get("/trial-balance")
def read_trial_balance(day: date, ctx: Context = allowed(ACCOUNTS)) -> TrialBalance:
    return reports.trial_balance(ctx, day)


@router.get("/cash-flow")
def read_cash_flow(since: date, until: date, ctx: Context = allowed(ACCOUNTS)) -> CashFlow:
    service.check_period(since, until)
    return reports.cash_flow(ctx, since, until)


@router.get("/ledger/{account_id}")
def read_ledger(
    account_id: uuid.UUID,
    since: date,
    until: date,
    ctx: Context = allowed(ACCOUNTS),
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> Ledger:
    service.check_period(since, until)
    return reports.ledger(ctx, account_id, since, until, offset=offset, limit=limit)
