import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_FLOOR, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.context import Context
from app.core.errors import Conflict, Forbidden, NotFound, RuleViolation
from app.core.hooks import Hook
from app.core.ids import new_id
from app.core.money import ZERO, round_money
from app.core.permissions import Permission
from app.modules.accounting import chart
from app.modules.accounting import service as accounting
from app.modules.accounting.service import credit, debit
from app.modules.audit.service import record
from app.modules.catalog.repository import PackItem, packs_by_id, prices_at, search_packs
from app.modules.customers import service as customers
from app.modules.customers.models import Customer
from app.modules.inventory import ledger
from app.modules.inventory import repository as stock
from app.modules.inventory.ledger import Adding, Source, Taken, Taking
from app.modules.members.schemas import ManagerApproval
from app.modules.members.service import verify_approval
from app.modules.organizations.models import Branch, Device, Organization
from app.modules.organizations.service import get_organization
from app.modules.payments import service as payments
from app.modules.payments.models import Shift
from app.modules.payments.service import MONEY_METHODS, PaymentInput, Tender
from app.modules.platform.service import next_number
from app.modules.sales import repository
from app.modules.sales.models import Sale, SaleLine, SaleLineBatch, SaleReturn, SaleReturnLine
from app.modules.sales.pricing import Priced, PriceLine, price_sale
from app.modules.sales.schemas import (
    ReturnCreate,
    ReturnLineOutput,
    ReturnOutput,
    SaleCreate,
    SaleLineOutput,
    SaleOutput,
    SaleSummary,
    TillItem,
)
from app.modules.taxes import service as taxes


@dataclass(frozen=True)
class Concern:
    """Something about an offline sale that the server would not have allowed, or did not know."""

    kind: str
    details: dict[str, Any]


@dataclass
class SaleCheck:
    """What add-ons see before a sale is saved. They refuse a sale by raising an error."""

    data: SaleCreate
    items: Sequence[PackItem]
    branch_id: uuid.UUID
    occurred_at: datetime
    is_offline: bool
    # Add-ons note here what a person should look at in a sale that was made offline.
    concerns: list["Concern"] = field(default_factory=list)
    # Filled in by add-ons, for use after the sale is saved.
    notes: dict[str, Any] = field(default_factory=dict)


sale_checking: Hook[[Context, SaleCheck]] = Hook("sale_checking")
sale_completed: Hook[[Context, SaleCheck, Sale]] = Hook("sale_completed")
sale_returned: Hook[[Context, Sale, SaleReturn, Sequence[SaleReturnLine]]] = Hook("sale_returned")


@dataclass(frozen=True)
class OfflineSale:
    """A sale that already happened at a till without a connection. It is always accepted."""

    number: str
    occurred_at: datetime
    # What the till used, as that is what the customer paid. One rate for each line.
    tax_rates: Sequence[Decimal]
    tax_inclusive: bool
    # Filled in while the sale is saved.
    concerns: list[Concern] = field(default_factory=list)


# ---- What the till shows ----


def list_till_items(
    ctx: Context,
    branch_id: uuid.UUID,
    *,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    cursor: uuid.UUID | None = None,
    limit: int = 40,
) -> list[TillItem]:
    ctx.require_branch(branch_id)
    items = search_packs(
        ctx.db,
        ctx.organization_id,
        search=search,
        category_id=category_id,
        cursor=cursor,
        limit=limit,
    )
    return till_items(ctx, branch_id, items)


def till_items(ctx: Context, branch_id: uuid.UUID, items: Sequence[PackItem]) -> list[TillItem]:
    organization = get_organization(ctx)
    day = ledger.today(ctx)
    rates = _tax_rates(ctx, organization, items, day)
    levels = {
        variant.id: sellable
        for variant, _, _, sellable, _ in stock.stock_levels(
            ctx.db,
            ctx.organization_id,
            branch_id,
            day,
            variant_ids={item.variant.id for item in items},
        )
    }
    return [
        TillItem(
            id=item.pack.id,
            variant_id=item.variant.id,
            product_id=item.product.id,
            label=item.label,
            pack_name=item.pack.name,
            units=item.pack.units,
            unit=item.variant.unit,
            price=item.pack.price,
            barcode=item.pack.barcode,
            sku=item.variant.sku,
            tax_rate=rates[item.product.tax_code_id],
            is_service=item.product.kind == "service",
            sellable=levels.get(item.variant.id, ZERO),
        )
        for item in items
    ]


def _tax_rates(
    ctx: Context, organization: Organization, items: Sequence[PackItem], day: Any
) -> dict[uuid.UUID, Decimal]:
    codes = {item.product.tax_code_id for item in items}
    if not organization.tax_registered:
        return dict.fromkeys(codes, ZERO)
    return taxes.rates_on(ctx, codes, day)


# ---- Selling ----


def create_sale(ctx: Context, data: SaleCreate, offline: OfflineSale | None = None) -> SaleOutput:
    """Record a sale: payment, stock, cost and accounts together, or nothing at all."""
    shift = (
        payments.use_shift(ctx, data.shift_id)
        if offline is None
        else payments.shift_for_offline_sale(ctx, data.shift_id)
    )
    occurred_at = offline.occurred_at if offline else datetime.now(UTC)
    organization = get_organization(ctx)
    items = _load_items(ctx, data, check_prices=offline is None)
    rates = _tax_rates(ctx, organization, items, occurred_at.astimezone(ctx.timezone).date())
    line_rates = [rates[item.product.tax_code_id] for item in items]
    tax_inclusive = organization.prices_include_tax
    if offline:
        _note_differences(ctx, offline, data, items, line_rates, organization)
        line_rates, tax_inclusive = list(offline.tax_rates), offline.tax_inclusive
    priced = _price(ctx, tax_inclusive, data, line_rates)
    check = SaleCheck(data, items, shift.branch_id, occurred_at, offline is not None)
    if offline:
        check.concerns = offline.concerns
    sale_checking(ctx, check)

    customer = (
        customers.get_customer(ctx, data.customer_id, lock=True) if data.customer_id else None
    )
    if customer and not customer.is_active and offline is None:
        raise RuleViolation("This customer is no longer active.")
    total = sum((line.total for line in priced), ZERO)
    tenders, change = _settle(data.payments, total)
    approved_by = (
        None
        if offline
        else _check_authority(ctx, organization, data, priced, customer, tenders, shift.branch_id)
    )
    if offline is None:
        _check_loyalty(organization, tenders, customer)

    number = offline.number if offline else _receipt_number(ctx, shift)
    sale = Sale(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=number,
        branch_id=shift.branch_id,
        shift_id=shift.id,
        customer_id=customer.id if customer else None,
        occurred_at=occurred_at,
        discount=sum((line.discount for line in priced), ZERO),
        net=sum((line.net for line in priced), ZERO),
        tax=sum((line.tax for line in priced), ZERO),
        total=total,
        cost=ZERO,
        tendered=sum((payment.amount for payment in data.payments), ZERO),
        change=change,
        note=data.note,
        created_by=ctx.user_id,
        approved_by=approved_by,
        is_offline=offline is not None,
    )
    taken = ledger.take(
        ctx,
        shift.branch_id,
        [
            Taking(item.variant.id, line.quantity * item.pack.units)
            for line, item in zip(data.lines, items, strict=True)
        ],
        Source("sale", "sale", sale.id, occurred_at),
        allow_shortage=offline is not None,
    )
    sale.cost = sum((piece.value for piece in taken), ZERO)
    if customer:
        _apply_loyalty(ctx, organization, customer, sale, tenders)
    ctx.db.add(sale)
    ctx.db.flush()
    _save_lines(ctx, sale, data, items, priced, line_rates, taken)
    payments.record_payments(
        ctx,
        tenders,
        source_type="sale",
        source_id=sale.id,
        branch_id=shift.branch_id,
        shift_id=shift.id,
        occurred_at=occurred_at,
    )
    accounting.post(
        ctx,
        source_type="sale",
        source_id=sale.id,
        branch_id=shift.branch_id,
        reference=number,
        description=f"Sale {number}",
        occurred_at=occurred_at,
        lines=[
            *payments.payment_lines(tenders, sale.customer_id),
            credit(chart.SALES, sale.net),
            credit(chart.OUTPUT_TAX, sale.tax),
            debit(chart.COST_OF_SALES, sale.cost),
            credit(chart.INVENTORY, sale.cost),
        ],
    )
    if offline:
        payments.add_to_closed_shift(ctx, shift, sale.id, _amount(tenders, "cash"))
        _note_outcome(ctx, offline, organization, shift, priced, items, taken)
    if approved_by:
        record(ctx, "sale.approved", "sale", sale.id, number=number, approved_by=approved_by,
               discount=sale.discount)  # fmt: skip
    sale_completed(ctx, check, sale)
    return get_sale(ctx, sale.id)


def _load_items(ctx: Context, data: SaleCreate, *, check_prices: bool) -> list[PackItem]:
    found = packs_by_id(ctx.db, ctx.organization_id, [line.pack_id for line in data.lines])
    items = []
    changed = []
    for line in data.lines:
        item = found.get(line.pack_id)
        if item is None:
            raise NotFound("Product not found.")
        items.append(item)
        if not check_prices:
            continue
        if not item.is_active:
            raise Conflict(f"{item.label} is no longer on sale.", code="item_inactive")
        if line.unit_price != item.pack.price:
            changed.append({"pack_id": str(item.pack.id), "price": str(item.pack.price)})
    if changed:
        raise Conflict(
            "Some prices have changed. Check the new total.", code="price_changed", prices=changed
        )
    return items


def _price(
    ctx: Context, tax_inclusive: bool, data: SaleCreate, rates: Sequence[Decimal]
) -> list[Priced]:
    whole = ZERO
    for line in data.lines:
        amount = round_money(line.quantity * line.unit_price, ctx.currency)
        if line.discount > amount:
            raise RuleViolation("A discount is larger than the price.", code="discount_too_large")
        whole += amount - line.discount
    for value in [data.discount, *(line.discount for line in data.lines)]:
        if value != round_money(value, ctx.currency):
            raise RuleViolation("Discounts must be whole currency amounts.")
    if data.discount > whole:
        raise RuleViolation("The discount is larger than the total.", code="discount_too_large")
    return price_sale(
        [
            PriceLine(line.quantity, line.unit_price, line.discount, rate)
            for line, rate in zip(data.lines, rates, strict=True)
        ],
        data.discount,
        tax_inclusive=tax_inclusive,
        currency=ctx.currency,
    )


def _note_differences(
    ctx: Context,
    offline: OfflineSale,
    data: SaleCreate,
    items: Sequence[PackItem],
    rates: Sequence[Decimal],
    organization: Organization,
) -> None:
    """The customer paid what the till asked. Where that was out of date, someone should know."""
    prices = prices_at(
        ctx.db, ctx.organization_id, [item.pack.id for item in items], offline.occurred_at
    )
    for line, item, rate, used in zip(data.lines, items, rates, offline.tax_rates, strict=True):
        right = prices.get(item.pack.id, item.pack.price)
        if line.unit_price != right:
            offline.concerns.append(
                Concern(
                    "price",
                    {"item": item.label, "charged": str(line.unit_price), "price": str(right)},
                )
            )
        if used != rate or (rate and offline.tax_inclusive != organization.prices_include_tax):
            offline.concerns.append(
                Concern("tax", {"item": item.label, "used": str(used), "rate": str(rate)})
            )


def _note_outcome(
    ctx: Context,
    offline: OfflineSale,
    organization: Organization,
    shift: Shift,
    priced: Sequence[Priced],
    items: Sequence[PackItem],
    taken: Sequence[Taken],
) -> None:
    short: dict[int, Decimal] = defaultdict(Decimal)
    for piece in taken:
        short[piece.request] += piece.short
    for position, quantity in short.items():
        if quantity:
            item = items[position]
            offline.concerns.append(
                Concern(
                    "stock",
                    {
                        "item": item.label,
                        "variant_id": str(item.variant.id),
                        "short": str(quantity),
                        "unit": item.variant.unit,
                        "track_batches": item.product.track_batches,
                    },
                )
            )
    full = sum((line.amount for line in priced), ZERO)
    discount = sum((line.discount for line in priced), ZERO)
    if discount > full * organization.cashier_discount_limit and not ctx.can(
        Permission.SALES_OVERRIDE
    ):
        offline.concerns.append(Concern("discount", {"discount": str(discount)}))
    if shift.closed_at:
        offline.concerns.append(Concern("closed_till", {"closed_at": shift.closed_at.isoformat()}))


def _settle(given: Sequence[PaymentInput], total: Decimal) -> tuple[list[Tender], Decimal]:
    """Work out the change. Only cash can be more than what is due."""
    paid = sum((payment.amount for payment in given), ZERO)
    change = paid - total
    if change < 0:
        raise RuleViolation(
            "The payment does not cover the total.", code="underpaid", missing=str(-change)
        )
    cash = sum((payment.amount for payment in given if payment.method == "cash"), ZERO)
    if change > cash:
        raise RuleViolation("Only cash can be more than the total.", code="overpaid")
    return [
        Tender(
            payment.method,
            payment.amount - change if payment.method == "cash" else payment.amount,
            payment.reference,
        )
        for payment in given
    ], change


def _amount(tenders: Sequence[Tender], method: str) -> Decimal:
    return sum((tender.amount for tender in tenders if tender.method == method), ZERO)


def _check_authority(
    ctx: Context,
    organization: Organization,
    data: SaleCreate,
    priced: Sequence[Priced],
    customer: Customer | None,
    tenders: Sequence[Tender],
    branch_id: uuid.UUID,
) -> uuid.UUID | None:
    """Large discounts, and credit over the limit, need a manager."""
    reason = None
    full = sum((line.amount for line in priced), ZERO)
    discount = sum((line.discount for line in priced), ZERO)
    if discount > full * organization.cashier_discount_limit:
        reason = "This discount needs a manager's approval."
    on_credit = _amount(tenders, "credit")
    if on_credit:
        if customer is None:
            raise RuleViolation("Choose the customer who is buying on credit.", code="no_customer")
        owed = accounting.owed_by_party(ctx, "customer", [customer.id])[customer.id]
        if owed + on_credit > customer.credit_limit:
            reason = "This is over the customer's credit limit, so it needs a manager's approval."
    if reason is None or ctx.can(Permission.SALES_OVERRIDE):
        return ctx.membership_id if reason else None
    return _approve(ctx, data.approval, Permission.SALES_OVERRIDE, branch_id, reason)


def _approve(
    ctx: Context,
    approval: ManagerApproval | None,
    permission: Permission,
    branch_id: uuid.UUID,
    reason: str,
) -> uuid.UUID:
    if approval is None:
        raise Forbidden(reason, code="approval_required")
    return verify_approval(ctx, approval, permission, branch_id)


def _check_loyalty(
    organization: Organization, tenders: Sequence[Tender], customer: Customer | None
) -> None:
    amount = _amount(tenders, "loyalty")
    if not amount:
        return
    if customer is None:
        raise RuleViolation("Choose the customer whose points are used.", code="no_customer")
    value = organization.loyalty_point_value
    if not value or amount % value:
        raise RuleViolation("Use a whole number of points.", code="uneven_points")


def _apply_loyalty(
    ctx: Context,
    organization: Organization,
    customer: Customer,
    sale: Sale,
    tenders: Sequence[Tender],
) -> None:
    by_points = _amount(tenders, "loyalty")
    if by_points and organization.loyalty_point_value:
        points = int(by_points / organization.loyalty_point_value)
        customers.change_points(ctx, customer, -points, "sale_payment", sale.id)
    if organization.loyalty_spend_per_point:
        earned = (sale.total - by_points) / organization.loyalty_spend_per_point
        sale.points_earned = int(earned.to_integral_value(ROUND_FLOOR))
        customers.change_points(ctx, customer, sale.points_earned, "sale", sale.id)


def receipt_prefix(ctx: Context, shift: Shift) -> str:
    branch_code, device_code = ctx.db.execute(
        select(Branch.code, Device.code)
        .join(
            Device,
            (Device.organization_id == Branch.organization_id) & (Device.branch_id == Branch.id),
        )
        .where(Device.organization_id == ctx.organization_id, Device.id == shift.device_id)
    ).one()
    return f"{branch_code}-{device_code}"


def _receipt_number(ctx: Context, shift: Shift) -> str:
    # One counter per till, so busy tills never wait for each other.
    return next_number(ctx, f"sale:{shift.device_id}", receipt_prefix(ctx, shift))


def _save_lines(
    ctx: Context,
    sale: Sale,
    data: SaleCreate,
    items: Sequence[PackItem],
    priced: Sequence[Priced],
    rates: Sequence[Decimal],
    taken: Sequence[Taken],
) -> None:
    pieces: dict[int, list[Taken]] = defaultdict(list)
    for piece in taken:
        pieces[piece.request].append(piece)
    lines = [
        SaleLine(
            id=new_id(),
            organization_id=ctx.organization_id,
            sale_id=sale.id,
            pack_id=item.pack.id,
            variant_id=item.variant.id,
            label=item.label,
            quantity=line.quantity,
            units=line.quantity * item.pack.units,
            unit_price=line.unit_price,
            discount=price.discount,
            tax_code_id=item.product.tax_code_id,
            tax_rate=rates[position],
            net=price.net,
            tax=price.tax,
            total=price.total,
            cost=sum((piece.value for piece in pieces[position]), ZERO),
        )
        for position, (line, item, price) in enumerate(zip(data.lines, items, priced, strict=True))
    ]
    ctx.db.add_all(lines)
    ctx.db.flush()
    ctx.db.add_all(
        SaleLineBatch(
            organization_id=ctx.organization_id,
            sale_line_id=lines[position].id,
            batch_id=piece.batch_id,
            quantity=piece.quantity,
            value=piece.value,
        )
        for position, group in pieces.items()
        for piece in group
    )
    ctx.db.flush()


# ---- Looking up sales ----


def _own_only(ctx: Context) -> uuid.UUID | None:
    """Cashiers see their own sales. People who may view sales see everyone's."""
    if ctx.can(Permission.SALES_VIEW):
        return None
    ctx.require(Permission.SALES_CREATE)
    return ctx.user_id


def list_sales(ctx: Context, branch_id: uuid.UUID, **filters: Any) -> list[SaleSummary]:
    ctx.require_branch(branch_id)
    rows = repository.find_sales(
        ctx.db, ctx.organization_id, branch_id=branch_id, created_by=_own_only(ctx), **filters
    )
    return [
        SaleSummary(
            **{
                name: getattr(sale, name)
                for name in SaleSummary.model_fields
                if name != "customer_name"
            },
            customer_name=name,
        )
        for sale, name in rows
    ]


def _load_sale(ctx: Context, sale_id: uuid.UUID, *, lock: bool = False) -> Sale:
    query = (
        select(Sale)
        .where(Sale.organization_id == ctx.organization_id, Sale.id == sale_id)
        .options(selectinload(Sale.lines))
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    sale = ctx.db.scalar(query)
    if sale is None:
        raise NotFound("Sale not found.")
    ctx.require_branch(sale.branch_id)
    return sale


def get_sale(ctx: Context, sale_id: uuid.UUID) -> SaleOutput:
    sale = _load_sale(ctx, sale_id)
    own_only = _own_only(ctx)
    if own_only and sale.created_by != own_only and not ctx.can(Permission.SALES_REFUND):
        raise NotFound("Sale not found.")
    name = (
        ctx.db.scalar(
            select(Customer.name).where(
                Customer.organization_id == ctx.organization_id, Customer.id == sale.customer_id
            )
        )
        if sale.customer_id
        else None
    )
    see_costs = ctx.can(Permission.COSTS_VIEW)
    fields = {
        key: getattr(sale, key)
        for key in SaleOutput.model_fields
        if key not in {"customer_name", "lines", "payments", "cost"}
    }
    return SaleOutput(
        **fields,
        cost=sale.cost if see_costs else None,
        customer_name=name,
        lines=[
            SaleLineOutput.model_validate(line).model_copy(
                update={} if see_costs else {"cost": None}
            )
            for line in sale.lines
        ],
        payments=payments.payments_for(ctx, "sale", [sale.id])[sale.id],
    )


# ---- Returns ----


def create_return(ctx: Context, sale_id: uuid.UUID, data: ReturnCreate) -> ReturnOutput:
    """Take goods back and give money back. The original sale is never changed or deleted."""
    sale = _load_sale(ctx, sale_id, lock=True)
    approved_by = (
        ctx.membership_id
        if ctx.can(Permission.SALES_REFUND)
        else _approve(
            ctx,
            data.approval,
            Permission.SALES_REFUND,
            sale.branch_id,
            "A refund needs a manager's approval.",
        )
    )
    if data.shift_id:
        shift = payments.use_shift(ctx, data.shift_id)
        if shift.branch_id != sale.branch_id:
            raise RuleViolation("Return goods at the branch that sold them.", code="other_branch")
    elif any(refund.method == "cash" for refund in data.refunds):
        raise RuleViolation("Open a till to give cash back.", code="shift_required")

    now = datetime.now(UTC)
    returned = SaleReturn(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "sale_return", "RET"),
        sale_id=sale.id,
        branch_id=sale.branch_id,
        shift_id=data.shift_id,
        occurred_at=now,
        reason=data.reason,
        net=ZERO,
        tax=ZERO,
        total=ZERO,
        cost=ZERO,
        created_by=ctx.user_id,
        approved_by=approved_by,
    )
    lines, additions = _return_lines(ctx, sale, returned, data)
    _check_refunds(ctx, sale, returned.total, data.refunds)
    ctx.db.add(returned)
    ctx.db.flush()
    ctx.db.add_all(lines)
    before = sale.returned_total
    sale.returned_total += returned.total
    if sale.customer_id:
        _undo_loyalty(ctx, sale, returned, before, data.refunds)
    source = Source("sale_return", "sale_return", returned.id, now)
    added = ledger.add(ctx, sale.branch_id, additions, source, allow_no_batch=True)
    tenders = [Tender(item.method, -item.amount, item.reference) for item in data.refunds]
    payments.record_payments(
        ctx,
        tenders,
        source_type="sale_return",
        source_id=returned.id,
        branch_id=sale.branch_id,
        shift_id=data.shift_id,
        occurred_at=now,
    )
    accounting.post(
        ctx,
        source_type="sale_return",
        source_id=returned.id,
        branch_id=sale.branch_id,
        reference=returned.number,
        description=f"Return of sale {sale.number}",
        occurred_at=now,
        lines=[
            *payments.payment_lines(tenders, sale.customer_id),
            debit(chart.SALES, returned.net),
            debit(chart.OUTPUT_TAX, returned.tax),
            debit(chart.INVENTORY, added.inventory_change),
            credit(chart.COST_OF_SALES, added.inventory_change),
        ],
    )
    record(
        ctx,
        "sale.returned",
        "sale",
        sale.id,
        number=sale.number,
        return_number=returned.number,
        total=returned.total,
        reason=data.reason,
        approved_by=approved_by,
    )
    ctx.db.flush()
    sale_returned(ctx, sale, returned, lines)
    return ReturnOutput(
        **{
            name: getattr(returned, name)
            for name in ReturnOutput.model_fields
            if name not in {"lines", "payments"}
        },
        lines=[ReturnLineOutput.model_validate(line) for line in lines],
        payments=payments.payments_for(ctx, "sale_return", [returned.id])[returned.id],
    )


def _return_lines(
    ctx: Context, sale: Sale, returned: SaleReturn, data: ReturnCreate
) -> tuple[list[SaleReturnLine], list[Adding]]:
    by_id = {line.id: line for line in sale.lines}
    lines: list[SaleReturnLine] = []
    additions: list[Adding] = []
    for request in data.lines:
        line = by_id.get(request.sale_line_id)
        if line is None:
            raise NotFound("This item was not part of the sale.")
        if line.returned + request.quantity > line.quantity:
            raise Conflict(f"Too many of {line.label} for this sale.", code="too_many_returned")
        if line.returned + request.quantity == line.quantity:
            # The last part takes what is left, so all refunds together equal the price paid.
            total = line.total - line.returned_total
            tax = line.tax - line.returned_tax
        else:
            part = request.quantity / line.quantity
            total = min(round_money(line.total * part, ctx.currency),
                        line.total - line.returned_total)  # fmt: skip
            tax = min(
                round_money(line.tax * part, ctx.currency), line.tax - line.returned_tax, total
            )
        line.returned += request.quantity
        line.returned_total += total
        line.returned_tax += tax
        back = _restock(ctx, line, request.quantity) if request.restock else []
        additions += back
        cost = sum((item.value for item in back), ZERO)
        returned.net += total - tax
        returned.tax += tax
        returned.total += total
        returned.cost += cost
        lines.append(
            SaleReturnLine(
                id=new_id(),
                organization_id=ctx.organization_id,
                return_id=returned.id,
                sale_line_id=line.id,
                quantity=request.quantity,
                net=total - tax,
                tax=tax,
                total=total,
                cost=cost,
                restocked=request.restock,
            )
        )
    return lines, additions


def _restock(ctx: Context, line: SaleLine, quantity: Decimal) -> list[Adding]:
    """Put goods back into the batches they came from, at the cost they left with."""
    remaining = quantity * line.units / line.quantity
    pieces = ctx.db.scalars(
        select(SaleLineBatch)
        .where(
            SaleLineBatch.organization_id == ctx.organization_id,
            SaleLineBatch.sale_line_id == line.id,
        )
        .order_by(SaleLineBatch.id.desc())
        .execution_options(populate_existing=True)
    )
    additions = []
    for piece in pieces:
        amount = min(remaining, piece.quantity - piece.restocked)
        if amount <= 0:
            continue
        piece.restocked += amount
        remaining -= amount
        value = ledger.value_of(amount, piece.value / piece.quantity)
        additions.append(Adding(line.variant_id, amount, value, piece.batch_id))
    return additions


def _check_refunds(
    ctx: Context, sale: Sale, total: Decimal, refunds: Sequence[PaymentInput]
) -> None:
    """Refund in kind: credit cancels debt, points come back as points, money as money."""
    if sum((refund.amount for refund in refunds), ZERO) != total:
        raise RuleViolation(
            f"The refund must be exactly {total.normalize():f}.",
            code="refund_mismatch",
            total=str(total),
        )

    def kind(method: str) -> str:
        return "money" if method in MONEY_METHODS else method

    left: dict[str, Decimal] = defaultdict(lambda: ZERO)
    return_ids = ctx.db.scalars(
        select(SaleReturn.id).where(
            SaleReturn.organization_id == ctx.organization_id, SaleReturn.sale_id == sale.id
        )
    ).all()
    for payment in payments.payments_for(ctx, "sale", [sale.id])[sale.id]:
        left[kind(payment.method)] += payment.amount
    for earlier in payments.payments_for(ctx, "sale_return", return_ids).values():
        for payment in earlier:
            left[kind(payment.method)] += payment.amount
    for refund in refunds:
        name = kind(refund.method)
        left[name] -= refund.amount
        if left[name] < 0:
            raise RuleViolation(
                {
                    "money": "This is more money than the customer paid for this sale.",
                    "credit": "This is more than was bought on credit in this sale.",
                    "loyalty": "This is more than was paid with points in this sale.",
                }[name],
                code="refund_method",
            )


def _undo_loyalty(
    ctx: Context,
    sale: Sale,
    returned: SaleReturn,
    before: Decimal,
    refunds: Sequence[PaymentInput],
) -> None:
    customer = ctx.db.scalar(
        select(Customer)
        .where(Customer.organization_id == ctx.organization_id, Customer.id == sale.customer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if customer is None or customer.erased_at:
        return
    if sale.points_earned and sale.total:
        after = before + returned.total
        lost = int(sale.points_earned * after / sale.total) - int(
            sale.points_earned * before / sale.total
        )
        # Points already spent are not chased.
        customers.change_points(
            ctx, customer, -min(lost, customer.loyalty_points), "sale_return", returned.id
        )
    value = get_organization(ctx).loyalty_point_value
    points_back = sum((item.amount for item in refunds if item.method == "loyalty"), ZERO)
    if points_back and value:
        customers.change_points(ctx, customer, int(points_back / value), "sale_return", returned.id)


def list_returns(ctx: Context, sale_id: uuid.UUID) -> list[ReturnOutput]:
    get_sale(ctx, sale_id)
    rows = ctx.db.scalars(
        select(SaleReturn)
        .where(SaleReturn.organization_id == ctx.organization_id, SaleReturn.sale_id == sale_id)
        .order_by(SaleReturn.id)
    ).all()
    paid = payments.payments_for(ctx, "sale_return", [row.id for row in rows])
    lines: dict[uuid.UUID, list[ReturnLineOutput]] = defaultdict(list)
    for line in ctx.db.scalars(
        select(SaleReturnLine).where(
            SaleReturnLine.organization_id == ctx.organization_id,
            SaleReturnLine.return_id.in_([row.id for row in rows]),
        )
    ):
        lines[line.return_id].append(ReturnLineOutput.model_validate(line))
    return [
        ReturnOutput(
            **{
                name: getattr(row, name)
                for name in ReturnOutput.model_fields
                if name not in {"lines", "payments"}
            },
            lines=lines[row.id],
            payments=paid[row.id],
        )
        for row in rows
    ]
