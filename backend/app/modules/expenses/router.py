import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Decision, Page, Reason
from app.modules.expenses import service
from app.modules.expenses.service import ExpenseCategory, ExpenseInput, ExpenseOutput
from app.modules.platform.service import run_once

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Expenses"])
CREATE = Permission.EXPENSES_CREATE
APPROVE = Permission.EXPENSES_APPROVE


@router.get("/expense-categories")
def list_categories(ctx: Context = allowed(CREATE)) -> list[ExpenseCategory]:
    return service.list_categories(ctx)


@router.get("/expenses")
def list_expenses(
    branch_id: uuid.UUID,
    ctx: Context = allowed(CREATE),
    status: Literal["pending", "approved", "rejected", "cancelled"] | None = None,
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ExpenseOutput]:
    """People who may not approve expenses see only their own."""
    rows = service.list_expenses(ctx, branch_id, status=status, cursor=cursor, limit=limit + 1)
    return Page.of(rows, limit)


@router.post("/expenses", status_code=201)
def create_expense(
    data: ExpenseInput, key: IdempotencyKey = None, ctx: Context = allowed(CREATE)
) -> ExpenseOutput:
    return run_once(
        ctx, "expense", key, data, ExpenseOutput, lambda: service.create_expense(ctx, data)
    )


@router.post("/expenses/{expense_id}/decision")
def decide_expense(
    expense_id: uuid.UUID, data: Decision, ctx: Context = allowed(APPROVE)
) -> ExpenseOutput:
    return service.decide_expense(ctx, expense_id, data.approve)


@router.post("/expenses/{expense_id}/cancel")
def cancel_expense(
    expense_id: uuid.UUID, data: Reason, ctx: Context = allowed(APPROVE)
) -> ExpenseOutput:
    return service.cancel_expense(ctx, expense_id, data.reason)
