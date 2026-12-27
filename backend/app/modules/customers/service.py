import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select, tuple_

from app.core.context import Context
from app.core.errors import Conflict, Forbidden, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.money import ZERO
from app.core.permissions import Permission
from app.modules.accounting import chart
from app.modules.accounting import service as accounting
from app.modules.accounting.models import JournalEntry, JournalLine
from app.modules.accounting.service import credit
from app.modules.audit.service import record
from app.modules.catalog.repository import contains
from app.modules.customers.models import Customer, CustomerPayment, LoyaltyMovement
from app.modules.customers.schemas import (
    CustomerCreate,
    CustomerOutput,
    CustomerPaymentInput,
    CustomerPaymentOutput,
    CustomerUpdate,
    StatementLine,
)
from app.modules.organizations.service import get_branch
from app.modules.payments import service as payments
from app.modules.payments.service import Tender
from app.modules.platform.service import next_number


def balances(ctx: Context, customer_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """What each customer owes, taken from the accounts so the two can never differ."""
    ids = list(customer_ids)
    rows = ctx.db.execute(
        select(JournalLine.customer_id, func.sum(JournalLine.debit - JournalLine.credit))
        .where(JournalLine.organization_id == ctx.organization_id, JournalLine.customer_id.in_(ids))
        .group_by(JournalLine.customer_id)
    )
    found = {customer_id: amount for customer_id, amount in rows if customer_id}
    return {customer_id: found.get(customer_id, ZERO) for customer_id in ids}


def describe(ctx: Context, customers: Iterable[Customer]) -> list[CustomerOutput]:
    customers = list(customers)
    owed = balances(ctx, [item.id for item in customers])
    return [
        CustomerOutput(
            **{
                name: getattr(item, name)
                for name in CustomerOutput.model_fields
                if name != "balance"
            },
            balance=owed[item.id],
        )
        for item in customers
    ]


def list_customers(
    ctx: Context,
    *,
    search: str | None,
    cursor: uuid.UUID | None,
    limit: int,
    owing_only: bool = False,
) -> list[CustomerOutput]:
    query = select(Customer).where(
        Customer.organization_id == ctx.organization_id, Customer.erased_at.is_(None)
    )
    for word in (search or "").split():
        query = query.where(
            or_(Customer.name.ilike(contains(word)), Customer.phone.ilike(contains(word)))
        )
    if owing_only:
        query = query.where(
            Customer.id.in_(
                select(JournalLine.customer_id)
                .where(
                    JournalLine.organization_id == ctx.organization_id,
                    JournalLine.customer_id.is_not(None),
                )
                .group_by(JournalLine.customer_id)
                .having(func.sum(JournalLine.debit - JournalLine.credit) > 0)
            )
        )
    if cursor:
        after = select(Customer.name, Customer.id).where(
            Customer.organization_id == ctx.organization_id, Customer.id == cursor
        )
        query = query.where(tuple_(Customer.name, Customer.id) > after.scalar_subquery())
    return describe(ctx, ctx.db.scalars(query.order_by(Customer.name, Customer.id).limit(limit)))


def get_customer(ctx: Context, customer_id: uuid.UUID, *, lock: bool = False) -> Customer:
    query = select(Customer).where(
        Customer.organization_id == ctx.organization_id,
        Customer.id == customer_id,
        Customer.erased_at.is_(None),
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    customer = ctx.db.scalar(query)
    if customer is None:
        raise NotFound("Customer not found.")
    return customer


def _check_credit_permission(ctx: Context, changing: bool) -> None:
    if changing and not ctx.can(Permission.SALES_OVERRIDE):
        raise Forbidden("Only a manager can change how much a customer may owe.")


def create_customer(ctx: Context, data: CustomerCreate) -> CustomerOutput:
    _check_credit_permission(ctx, data.credit_limit > 0)
    customer = Customer(id=new_id(), organization_id=ctx.organization_id, **data.model_dump())
    ctx.db.add(customer)
    ctx.db.flush()
    record(ctx, "customer.created", "customer", customer.id)
    return describe(ctx, [customer])[0]


def update_customer(ctx: Context, customer_id: uuid.UUID, data: CustomerUpdate) -> CustomerOutput:
    customer = get_customer(ctx, customer_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    for name in ("name", "credit_limit", "is_active"):
        if name in changes and changes[name] is None:
            raise RuleViolation(f"{name.replace('_', ' ').capitalize()} cannot be empty.")
    limit = changes.get("credit_limit", customer.credit_limit)
    _check_credit_permission(ctx, limit != customer.credit_limit)
    changed = [name for name, value in changes.items() if getattr(customer, name) != value]
    for name in changed:
        setattr(customer, name, changes[name])
    if changed:
        # Names of fields only: personal details do not belong in the permanent activity log.
        details = {"credit_limit": limit} if "credit_limit" in changed else {}
        record(ctx, "customer.updated", "customer", customer.id, fields=changed, **details)
    ctx.db.flush()
    return describe(ctx, [customer])[0]


def erase_customer(ctx: Context, customer_id: uuid.UUID) -> None:
    """Remove a person's details on request. Their past sales stay, without a name."""
    customer = get_customer(ctx, customer_id, lock=True)
    if balances(ctx, [customer.id])[customer.id] != 0:
        raise RuleViolation("Settle what is owed before erasing.", code="balance_not_zero")
    customer.name = "Erased customer"
    customer.phone = customer.email = customer.tax_number = None
    customer.address = customer.note = None
    customer.credit_limit = ZERO
    customer.is_active = False
    customer.erased_at = datetime.now(UTC)
    record(ctx, "customer.erased", "customer", customer.id)
    ctx.db.flush()


def take_payment(
    ctx: Context, customer_id: uuid.UUID, data: CustomerPaymentInput
) -> CustomerPaymentOutput:
    branch = get_branch(ctx, data.branch_id)
    if data.method == "cash" and data.shift_id is None:
        raise RuleViolation("Open a till to take cash.", code="shift_required")
    if data.shift_id and payments.use_shift(ctx, data.shift_id).branch_id != branch.id:
        raise RuleViolation("This till belongs to another branch.")
    customer = get_customer(ctx, customer_id, lock=True)
    owed = balances(ctx, [customer.id])[customer.id]
    if data.amount > owed:
        raise Conflict(
            "This is more than the customer owes.", code="overpayment", balance=str(owed)
        )
    payment = CustomerPayment(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "customer_payment", "CPY"),
        customer_id=customer.id,
        branch_id=branch.id,
        amount=data.amount,
        created_by=ctx.user_id,
    )
    ctx.db.add(payment)
    ctx.db.flush()
    tender = Tender(data.method, data.amount, data.reference)
    now = datetime.now(UTC)
    payments.record_payments(
        ctx,
        [tender],
        source_type="customer_payment",
        source_id=payment.id,
        branch_id=branch.id,
        shift_id=data.shift_id,
        occurred_at=now,
    )
    accounting.post(
        ctx,
        source_type="customer_payment",
        source_id=payment.id,
        branch_id=branch.id,
        reference=payment.number,
        description="Payment from a customer",
        occurred_at=now,
        lines=[
            *payments.payment_lines([tender], None),
            credit(chart.RECEIVABLE, data.amount, customer_id=customer.id),
        ],
    )
    record(ctx, "customer.paid", "customer", customer.id, number=payment.number, amount=data.amount)
    return CustomerPaymentOutput(
        id=payment.id, number=payment.number, amount=payment.amount, balance=owed - data.amount
    )


def statement(
    ctx: Context, customer_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
) -> list[StatementLine]:
    get_customer(ctx, customer_id)
    query = (
        select(JournalLine, JournalEntry)
        .join(
            JournalEntry,
            (JournalEntry.organization_id == JournalLine.organization_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(
            JournalLine.organization_id == ctx.organization_id,
            JournalLine.customer_id == customer_id,
        )
    )
    if cursor:
        query = query.where(JournalLine.id < cursor)
    return [
        StatementLine(
            id=line.id,
            entry_date=entry.entry_date,
            occurred_at=entry.occurred_at,
            description=entry.description,
            reference=entry.reference,
            amount=line.debit - line.credit,
        )
        for line, entry in ctx.db.execute(query.order_by(JournalLine.id.desc()).limit(limit))
    ]


def change_points(
    ctx: Context, customer: Customer, points: int, source_type: str, source_id: uuid.UUID
) -> None:
    if not points:
        return
    if customer.loyalty_points + points < 0:
        raise Conflict("The customer does not have enough points.", code="not_enough_points")
    customer.loyalty_points += points
    ctx.db.add(
        LoyaltyMovement(
            organization_id=ctx.organization_id,
            customer_id=customer.id,
            points=points,
            source_type=source_type,
            source_id=source_id,
        )
    )
    ctx.db.flush()
