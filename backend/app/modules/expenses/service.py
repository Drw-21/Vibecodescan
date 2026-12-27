import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal

from pydantic import Field
from sqlalchemy import select

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.money import NonNegativeMoney, PositiveMoney
from app.core.permissions import Permission
from app.core.schemas import Input, Output
from app.modules.accounting import chart
from app.modules.accounting import service as accounting
from app.modules.accounting.models import Account
from app.modules.accounting.reports import COST_ACCOUNTS
from app.modules.accounting.service import debit
from app.modules.audit.service import record
from app.modules.expenses.models import Expense
from app.modules.organizations.service import get_branch, get_organization
from app.modules.payments import service as payments
from app.modules.payments.service import MoneyMethod, Tender
from app.modules.platform.service import next_number


class ExpenseInput(Input):
    branch_id: uuid.UUID
    account_id: uuid.UUID
    description: str = Field(min_length=1, max_length=300)
    paid_to: str | None = Field(default=None, max_length=200)
    spent_on: date
    net: PositiveMoney
    tax: NonNegativeMoney = Decimal("0")
    method: MoneyMethod
    reference: str | None = Field(default=None, max_length=100)
    shift_id: uuid.UUID | None = None


class ExpenseOutput(Output):
    id: uuid.UUID
    number: str
    branch_id: uuid.UUID
    account_id: uuid.UUID
    account_name: str
    description: str
    paid_to: str | None
    spent_on: date
    net: Decimal
    tax: Decimal
    method: str
    reference: str | None
    status: str
    created_by: uuid.UUID | None
    created_at: datetime


class ExpenseCategory(Output):
    id: uuid.UUID
    name: str


def list_categories(ctx: Context) -> list[ExpenseCategory]:
    """The expense accounts a person may choose. The cost of goods is recorded by sales."""
    automatic = COST_ACCOUNTS | {chart.CASH_OVER_SHORT, chart.LOYALTY_EXPENSE}
    return [
        ExpenseCategory(id=account.id, name=account.name)
        for account in accounting.list_accounts(ctx)
        if account.type == "expense" and account.is_active and account.system_key not in automatic
    ]


def create_expense(ctx: Context, data: ExpenseInput) -> ExpenseOutput:
    get_branch(ctx, data.branch_id)
    if data.account_id not in {category.id for category in list_categories(ctx)}:
        raise RuleViolation("Choose an expense category.", code="wrong_category")
    if data.spent_on > datetime.now(ctx.timezone).date():
        raise RuleViolation("The date is in the future.")
    if data.tax and not get_organization(ctx).tax_registered:
        raise RuleViolation(
            "Your business is not registered for tax, so include the tax in the amount.",
            code="not_tax_registered",
        )
    may_approve = ctx.can(Permission.EXPENSES_APPROVE)
    if data.shift_id:
        if not may_approve:
            raise RuleViolation("Cash from a till needs someone who may approve expenses.")
        payments.take_from_till(
            ctx, data.shift_id, data.branch_id, data.method, data.net + data.tax
        )
    expense = Expense(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "expense", "EXP"),
        status="pending",
        created_by=ctx.user_id,
        **data.model_dump(),
    )
    ctx.db.add(expense)
    ctx.db.flush()
    record(
        ctx,
        "expense.recorded",
        "expense",
        expense.id,
        number=expense.number,
        amount=expense.net + expense.tax,
    )
    if may_approve:
        _approve(ctx, expense)
    return _describe(ctx, [expense])[0]


def _expense(ctx: Context, expense_id: uuid.UUID) -> Expense:
    expense = ctx.db.scalar(
        select(Expense)
        .where(Expense.organization_id == ctx.organization_id, Expense.id == expense_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if expense is None:
        raise NotFound("Expense not found.")
    ctx.require_branch(expense.branch_id)
    return expense


def _approve(ctx: Context, expense: Expense) -> None:
    expense.status = "approved"
    expense.decided_by = ctx.user_id
    expense.decided_at = datetime.now(UTC)
    occurred_at = datetime.combine(expense.spent_on, time(12), ctx.timezone)
    tender = Tender(expense.method, -(expense.net + expense.tax), expense.reference)
    payments.record_payments(
        ctx,
        [tender],
        source_type="expense",
        source_id=expense.id,
        branch_id=expense.branch_id,
        shift_id=expense.shift_id,
        occurred_at=occurred_at,
    )
    accounting.post(
        ctx,
        source_type="expense",
        source_id=expense.id,
        branch_id=expense.branch_id,
        reference=expense.number,
        description=expense.description,
        occurred_at=occurred_at,
        lines=[
            debit(expense.account_id, expense.net),
            debit(chart.INPUT_TAX, expense.tax),
            *payments.payment_lines([tender], None),
        ],
    )


def decide_expense(ctx: Context, expense_id: uuid.UUID, approve: bool) -> ExpenseOutput:
    expense = _expense(ctx, expense_id)
    if expense.status != "pending":
        raise Conflict("This expense was already decided.", code="already_decided")
    if approve:
        _approve(ctx, expense)
    else:
        expense.status = "rejected"
        expense.decided_by = ctx.user_id
        expense.decided_at = datetime.now(UTC)
    record(ctx, f"expense.{expense.status}", "expense", expense.id, number=expense.number)
    ctx.db.flush()
    return _describe(ctx, [expense])[0]


def cancel_expense(ctx: Context, expense_id: uuid.UUID, reason: str) -> ExpenseOutput:
    """Undo an expense that was recorded by mistake."""
    expense = _expense(ctx, expense_id)
    if expense.status != "approved":
        raise Conflict("Only an approved expense can be cancelled.", code="not_approved")
    expense.status = "cancelled"
    payments.record_payments(
        ctx,
        [Tender(expense.method, expense.net + expense.tax, expense.reference)],
        source_type="expense_cancelled",
        source_id=expense.id,
        branch_id=expense.branch_id,
        shift_id=payments.open_shift_of(ctx, "expense", expense.id),
        occurred_at=datetime.now(UTC),
    )
    accounting.cancel_source(
        ctx, "expense", expense.id, f"Expense {expense.number} cancelled: {reason}"
    )
    record(ctx, "expense.cancelled", "expense", expense.id, number=expense.number, reason=reason)
    ctx.db.flush()
    return _describe(ctx, [expense])[0]


def _describe(ctx: Context, expenses: list[Expense]) -> list[ExpenseOutput]:
    names = dict(
        list(
            ctx.db.execute(
                select(Account.id, Account.name).where(
                    Account.organization_id == ctx.organization_id,
                    Account.id.in_({expense.account_id for expense in expenses}),
                )
            )
        )
    )
    return [
        ExpenseOutput(
            **{
                name: getattr(expense, name)
                for name in ExpenseOutput.model_fields
                if name != "account_name"
            },
            account_name=names[expense.account_id],
        )
        for expense in expenses
    ]


def list_expenses(
    ctx: Context,
    branch_id: uuid.UUID,
    *,
    status: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[ExpenseOutput]:
    ctx.require_branch(branch_id)
    query = select(Expense).where(
        Expense.organization_id == ctx.organization_id, Expense.branch_id == branch_id
    )
    if not ctx.can(Permission.EXPENSES_APPROVE):
        query = query.where(Expense.created_by == ctx.user_id)
    if status:
        query = query.where(Expense.status == status)
    if cursor:
        query = query.where(Expense.id < cursor)
    return _describe(ctx, list(ctx.db.scalars(query.order_by(Expense.id.desc()).limit(limit))))
