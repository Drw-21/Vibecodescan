import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.money import ZERO, round_money
from app.core.permissions import Permission
from app.modules.accounting import chart
from app.modules.accounting import service as accounting
from app.modules.accounting.schemas import StatementLine
from app.modules.accounting.service import credit, debit
from app.modules.audit.service import record
from app.modules.catalog.models import Product, Variant
from app.modules.catalog.repository import Item, PackItem, packs_by_id
from app.modules.inventory import ledger
from app.modules.inventory.ledger import Adding, Taking, now_source
from app.modules.organizations.service import apply_changes, get_branch, get_organization
from app.modules.payments import service as payments
from app.modules.payments.service import Tender
from app.modules.platform.service import next_number
from app.modules.purchasing import repository
from app.modules.purchasing.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReturn,
    Supplier,
    SupplierInvoice,
    SupplierPayment,
)
from app.modules.purchasing.schemas import (
    InvoiceInput,
    InvoiceOutput,
    OrderInput,
    OrderLineOutput,
    OrderOutput,
    PurchaseReturnInput,
    PurchaseReturnOutput,
    ReceiptInput,
    ReceiptLineOutput,
    ReceiptOutput,
    SupplierCreate,
    SupplierOutput,
    SupplierPaymentInput,
    SupplierPaymentOutput,
    SupplierPrice,
    SupplierUpdate,
)

# ---- Suppliers ----


def _describe_suppliers(ctx: Context, suppliers: Sequence[Supplier]) -> list[SupplierOutput]:
    owed = accounting.owed_by_party(ctx, "supplier", [item.id for item in suppliers])
    measured = repository.lead_times(ctx.db, ctx.organization_id)
    extra = {"balance", "measured_lead_days", "measured_orders"}
    return [
        SupplierOutput(
            **{
                name: getattr(item, name)
                for name in SupplierOutput.model_fields
                if name not in extra
            },
            balance=owed[item.id],
            measured_lead_days=measured.get(item.id, (None, 0))[0],
            measured_orders=measured.get(item.id, (None, 0))[1],
        )
        for item in suppliers
    ]


def list_suppliers(ctx: Context, **filters: Any) -> list[SupplierOutput]:
    return _describe_suppliers(
        ctx, repository.find_suppliers(ctx.db, ctx.organization_id, **filters)
    )


def _supplier(ctx: Context, supplier_id: uuid.UUID, *, active: bool = False) -> Supplier:
    supplier = ctx.db.scalar(
        select(Supplier).where(
            Supplier.organization_id == ctx.organization_id, Supplier.id == supplier_id
        )
    )
    if supplier is None:
        raise NotFound("Supplier not found.")
    if active and not supplier.is_active:
        raise RuleViolation("This supplier is no longer active.")
    return supplier


def get_supplier(ctx: Context, supplier_id: uuid.UUID) -> SupplierOutput:
    return _describe_suppliers(ctx, [_supplier(ctx, supplier_id)])[0]


def create_supplier(ctx: Context, data: SupplierCreate) -> SupplierOutput:
    supplier = Supplier(id=new_id(), organization_id=ctx.organization_id, **data.model_dump())
    ctx.db.add(supplier)
    ctx.db.flush()
    record(ctx, "supplier.created", "supplier", supplier.id, name=supplier.name)
    return get_supplier(ctx, supplier.id)


def update_supplier(ctx: Context, supplier_id: uuid.UUID, data: SupplierUpdate) -> SupplierOutput:
    supplier = _supplier(ctx, supplier_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("payment_days", 0) is None:
        raise RuleViolation("Payment days cannot be empty.")
    changed = apply_changes(supplier, changes)
    if changed:
        record(ctx, "supplier.updated", "supplier", supplier.id, changes=changed)
    ctx.db.flush()
    return get_supplier(ctx, supplier.id)


def supplier_statement(
    ctx: Context, supplier_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
) -> list[StatementLine]:
    _supplier(ctx, supplier_id)
    return accounting.party_statement(ctx, "supplier", supplier_id, cursor=cursor, limit=limit)


def supplier_prices(ctx: Context, variant_id: uuid.UUID, limit: int = 50) -> list[SupplierPrice]:
    return [
        SupplierPrice(
            id=line.id,
            supplier_id=receipt.supplier_id,
            supplier_name=name,
            received_at=receipt.received_at,
            pack_cost=line.unit_cost,
            units=line.units,
            unit_cost=(line.unit_cost / line.units).quantize(Decimal("0.0001")),
        )
        for line, receipt, name in repository.supplier_prices(
            ctx.db, ctx.organization_id, variant_id, limit
        )
    ]


# ---- Orders ----


def _items(ctx: Context, pack_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, PackItem]:
    wanted = set(pack_ids)
    found = packs_by_id(ctx.db, ctx.organization_id, wanted)
    if len(found) != len(wanted):
        raise NotFound("Product not found.")
    for item in found.values():
        if item.product.kind == "service":
            raise RuleViolation(f"{item.label} is a service, so it has no stock.")
    return found


def save_order(ctx: Context, data: OrderInput, order_id: uuid.UUID | None = None) -> OrderOutput:
    """Create a draft order, or replace the contents of one."""
    get_branch(ctx, data.branch_id)
    _supplier(ctx, data.supplier_id, active=True)
    items = _items(ctx, [line.pack_id for line in data.lines])
    if order_id is None:
        order = PurchaseOrder(
            id=new_id(),
            organization_id=ctx.organization_id,
            number=next_number(ctx, "purchase_order", "PO"),
            status="draft",
            created_by=ctx.user_id,
        )
        ctx.db.add(order)
    else:
        order = _order(ctx, order_id, lock=True)
        if order.status != "draft":
            raise Conflict("Only a draft order can be changed.", code="order_not_draft")
    order.supplier_id = data.supplier_id
    order.branch_id = data.branch_id
    order.expected_on = data.expected_on
    order.note = data.note
    order.lines = [
        PurchaseOrderLine(
            id=new_id(),
            organization_id=ctx.organization_id,
            order_id=order.id,
            pack_id=line.pack_id,
            variant_id=items[line.pack_id].variant.id,
            label=items[line.pack_id].label,
            quantity=line.quantity,
            units=items[line.pack_id].pack.units,
            unit_cost=line.unit_cost,
        )
        for line in data.lines
    ]
    ctx.db.flush()
    record(
        ctx,
        "purchase_order.created" if order_id is None else "purchase_order.updated",
        "purchase_order",
        order.id,
        number=order.number,
    )
    return get_order(ctx, order.id)


def _order(ctx: Context, order_id: uuid.UUID, *, lock: bool = False) -> PurchaseOrder:
    query = (
        select(PurchaseOrder)
        .where(PurchaseOrder.organization_id == ctx.organization_id, PurchaseOrder.id == order_id)
        .options(selectinload(PurchaseOrder.lines))
        .execution_options(populate_existing=True)
    )
    order = ctx.db.scalar(query.with_for_update() if lock else query)
    if order is None:
        raise NotFound("Order not found.")
    ctx.require_branch(order.branch_id)
    return order


def place_order(ctx: Context, order_id: uuid.UUID) -> OrderOutput:
    order = _order(ctx, order_id, lock=True)
    if order.status != "draft":
        raise Conflict("This order was already placed.", code="order_not_draft")
    order.status = "ordered"
    order.ordered_at = datetime.now(UTC)
    if order.expected_on is None:
        days = _expected_days(ctx, order.supplier_id)
        if days is not None:
            order.expected_on = ledger.today(ctx) + timedelta(days=days)
    record(ctx, "purchase_order.placed", "purchase_order", order.id, number=order.number)
    ctx.db.flush()
    return get_order(ctx, order.id)


def _expected_days(ctx: Context, supplier_id: uuid.UUID) -> int | None:
    average, _ = repository.lead_times(ctx.db, ctx.organization_id).get(supplier_id, (None, 0))
    return round(average) if average is not None else _supplier(ctx, supplier_id).lead_days


def close_order(ctx: Context, order_id: uuid.UUID) -> OrderOutput:
    """Cancel an order, or stop waiting for the rest of one that partly arrived."""
    order = _order(ctx, order_id, lock=True)
    if order.status in {"received", "cancelled"}:
        raise Conflict("This order is already finished.", code="order_finished")
    order.status = "received" if order.status == "part_received" else "cancelled"
    record(ctx, "purchase_order.closed", "purchase_order", order.id, number=order.number)
    ctx.db.flush()
    return get_order(ctx, order.id)


def _names(ctx: Context, supplier_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = ctx.db.execute(
        select(Supplier.id, Supplier.name).where(
            Supplier.organization_id == ctx.organization_id, Supplier.id.in_(set(supplier_ids))
        )
    )
    return dict(list(rows))


def _describe_orders(ctx: Context, orders: Sequence[PurchaseOrder]) -> list[OrderOutput]:
    names = _names(ctx, [order.supplier_id for order in orders])
    variant_ids = {line.variant_id for order in orders for line in order.lines}
    tracked = set(
        ctx.db.scalars(
            select(Variant.id)
            .join(
                Product,
                (Product.organization_id == Variant.organization_id)
                & (Product.id == Variant.product_id),
            )
            .where(
                Variant.organization_id == ctx.organization_id,
                Variant.id.in_(variant_ids),
                Product.track_batches,
            )
        )
    )
    see_costs = ctx.can(Permission.COSTS_VIEW)
    return [
        OrderOutput(
            **{
                name: getattr(order, name)
                for name in OrderOutput.model_fields
                if name not in {"supplier_name", "total", "lines"}
            },
            supplier_name=names[order.supplier_id],
            total=sum((line.quantity * line.unit_cost for line in order.lines), ZERO)
            if see_costs
            else None,
            lines=[
                OrderLineOutput(
                    id=line.id,
                    pack_id=line.pack_id,
                    variant_id=line.variant_id,
                    label=line.label,
                    quantity=line.quantity,
                    units=line.units,
                    unit_cost=line.unit_cost if see_costs else None,
                    received=line.received,
                    track_batches=line.variant_id in tracked,
                )
                for line in order.lines
            ],
        )
        for order in orders
    ]


def get_order(ctx: Context, order_id: uuid.UUID) -> OrderOutput:
    return _describe_orders(ctx, [_order(ctx, order_id)])[0]


def list_orders(
    ctx: Context,
    branch_id: uuid.UUID,
    *,
    supplier_id: uuid.UUID | None,
    status: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[OrderOutput]:
    ctx.require_branch(branch_id)
    query = (
        select(PurchaseOrder)
        .where(
            PurchaseOrder.organization_id == ctx.organization_id,
            PurchaseOrder.branch_id == branch_id,
        )
        .options(selectinload(PurchaseOrder.lines))
    )
    if supplier_id:
        query = query.where(PurchaseOrder.supplier_id == supplier_id)
    if status:
        query = query.where(PurchaseOrder.status == status)
    if cursor:
        query = query.where(PurchaseOrder.id < cursor)
    rows = ctx.db.scalars(query.order_by(PurchaseOrder.id.desc()).limit(limit)).all()
    return _describe_orders(ctx, rows)


# ---- Receiving goods ----


def receive_goods(ctx: Context, data: ReceiptInput) -> ReceiptOutput:
    """Bring a delivery into stock. The bill may come later, so it is owed "not yet invoiced"."""
    get_branch(ctx, data.branch_id)
    _supplier(ctx, data.supplier_id)
    order = _order(ctx, data.order_id, lock=True) if data.order_id else None
    if order:
        if order.supplier_id != data.supplier_id or order.branch_id != data.branch_id:
            raise RuleViolation("This order is for another supplier or branch.")
        if order.status not in {"ordered", "part_received"}:
            raise Conflict("Nothing more is expected on this order.", code="order_not_open")
    items = _items(ctx, [line.pack_id for line in data.lines])
    costs = _receipt_costs(ctx, data, order)
    now = datetime.now(UTC)
    receipt = GoodsReceipt(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "goods_receipt", "GRN"),
        supplier_id=data.supplier_id,
        branch_id=data.branch_id,
        order_id=data.order_id,
        delivery_note=data.delivery_note,
        received_at=now,
        value=ZERO,
        created_by=ctx.user_id,
    )
    lines = []
    for line, cost in zip(data.lines, costs, strict=True):
        item = items[line.pack_id]
        if line.expiry_date and line.expiry_date < ledger.today(ctx):
            raise RuleViolation(f"{item.label} has already expired.", code="already_expired")
        lines.append(
            GoodsReceiptLine(
                id=new_id(),
                organization_id=ctx.organization_id,
                receipt_id=receipt.id,
                order_line_id=line.order_line_id,
                pack_id=line.pack_id,
                variant_id=item.variant.id,
                batch_id=ledger.ensure_batch(
                    ctx,
                    Item(item.variant, item.product),
                    line.batch_number,
                    line.expiry_date,
                ),
                label=item.label,
                quantity=line.quantity,
                units=item.pack.units,
                unit_cost=cost,
                value=ledger.value_of(line.quantity, cost),
            )
        )
    receipt.value = sum((line.value for line in lines), ZERO)
    ctx.db.add(receipt)
    ctx.db.flush()
    ctx.db.add_all(lines)
    if order:
        _count_received(order, lines, now)
    ctx.db.flush()
    added = ledger.add(
        ctx,
        data.branch_id,
        [
            Adding(line.variant_id, line.quantity * line.units, line.value, line.batch_id)
            for line in lines
        ],
        ledger.Source("purchase", "goods_receipt", receipt.id, now),
    )
    accounting.post(
        ctx,
        source_type="goods_receipt",
        source_id=receipt.id,
        branch_id=receipt.branch_id,
        reference=receipt.number,
        description="Goods received",
        occurred_at=now,
        lines=[
            debit(chart.INVENTORY, added.inventory_change),
            debit(chart.COST_OF_SALES, added.correction),
            credit(chart.GOODS_RECEIVED_NOT_INVOICED, receipt.value),
        ],
    )
    record(
        ctx,
        "goods.received",
        "goods_receipt",
        receipt.id,
        number=receipt.number,
        order=order.number if order else None,
    )
    return _describe_receipts(ctx, [receipt])[0]


def _receipt_costs(ctx: Context, data: ReceiptInput, order: PurchaseOrder | None) -> list[Decimal]:
    ordered = {line.id: line for line in order.lines} if order else {}
    costs = []
    for line in data.lines:
        expected = None
        if line.order_line_id:
            found = ordered.get(line.order_line_id)
            if found is None or found.pack_id != line.pack_id:
                raise RuleViolation("An item does not match the order.")
            expected = found.unit_cost
        cost = line.unit_cost if line.unit_cost is not None else expected
        if cost is None:
            raise RuleViolation("Enter what each item cost.", code="cost_required")
        if expected is not None and cost != expected:
            ctx.require(Permission.PURCHASING_MANAGE)
        costs.append(cost)
    return costs


def _count_received(order: PurchaseOrder, lines: Sequence[GoodsReceiptLine], now: datetime) -> None:
    by_id = {line.id: line for line in order.lines}
    for line in lines:
        if line.order_line_id:
            by_id[line.order_line_id].received += line.quantity
    complete = all(line.received >= line.quantity for line in order.lines)
    order.status = "received" if complete else "part_received"
    order.first_received_at = order.first_received_at or now


def _describe_receipts(ctx: Context, receipts: Sequence[GoodsReceipt]) -> list[ReceiptOutput]:
    names = _names(ctx, [receipt.supplier_id for receipt in receipts])
    lines: dict[uuid.UUID, list[GoodsReceiptLine]] = defaultdict(list)
    for line in ctx.db.scalars(
        select(GoodsReceiptLine)
        .where(
            GoodsReceiptLine.organization_id == ctx.organization_id,
            GoodsReceiptLine.receipt_id.in_([receipt.id for receipt in receipts]),
        )
        .order_by(GoodsReceiptLine.id)
    ):
        lines[line.receipt_id].append(line)
    see_costs = ctx.can(Permission.COSTS_VIEW)
    hidden: dict[str, Any] = {} if see_costs else {"unit_cost": None}
    return [
        ReceiptOutput(
            **{
                name: getattr(receipt, name)
                for name in ReceiptOutput.model_fields
                if name not in {"supplier_name", "lines", "value"}
            },
            supplier_name=names[receipt.supplier_id],
            value=receipt.value if see_costs else None,
            lines=[
                ReceiptLineOutput.model_validate(line).model_copy(update=hidden)
                for line in lines[receipt.id]
            ],
        )
        for receipt in receipts
    ]


def list_receipts(
    ctx: Context,
    branch_id: uuid.UUID,
    *,
    supplier_id: uuid.UUID | None,
    not_invoiced: bool,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[ReceiptOutput]:
    ctx.require_branch(branch_id)
    query = select(GoodsReceipt).where(
        GoodsReceipt.organization_id == ctx.organization_id, GoodsReceipt.branch_id == branch_id
    )
    if supplier_id:
        query = query.where(GoodsReceipt.supplier_id == supplier_id)
    if not_invoiced:
        query = query.where(GoodsReceipt.invoice_id.is_(None))
    if cursor:
        query = query.where(GoodsReceipt.id < cursor)
    rows = ctx.db.scalars(query.order_by(GoodsReceipt.id.desc()).limit(limit)).all()
    return _describe_receipts(ctx, rows)


# ---- Invoices ----


def _check_tax(ctx: Context, *amounts: Decimal) -> None:
    for amount in amounts:
        if amount != round_money(amount, ctx.currency):
            raise RuleViolation("Use whole currency amounts.")
    if amounts[-1] and not get_organization(ctx).tax_registered:
        raise RuleViolation(
            "Your business is not registered for tax, so tax cannot be claimed back. "
            "Include it in the cost instead.",
            code="not_tax_registered",
        )


def create_invoice(ctx: Context, data: InvoiceInput) -> InvoiceOutput:
    """Record a supplier's bill for goods that arrived. From here it is owed to the supplier."""
    supplier = _supplier(ctx, data.supplier_id)
    _check_tax(ctx, data.net, data.tax)
    if data.net + data.tax <= 0:
        raise RuleViolation("Enter the amount of the invoice.")
    if data.invoice_date > ledger.today(ctx):
        raise RuleViolation("The invoice date is in the future.")
    due = data.due_date or data.invoice_date + timedelta(days=supplier.payment_days)
    if due < data.invoice_date:
        raise RuleViolation("The due date is before the invoice date.")
    receipts = ctx.db.scalars(
        select(GoodsReceipt)
        .where(
            GoodsReceipt.organization_id == ctx.organization_id,
            GoodsReceipt.id.in_(data.receipt_ids),
            GoodsReceipt.supplier_id == supplier.id,
        )
        .order_by(GoodsReceipt.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    if len(receipts) != len(set(data.receipt_ids)):
        raise NotFound("Delivery not found.")
    if any(receipt.invoice_id for receipt in receipts):
        raise Conflict("One of these deliveries already has an invoice.", code="already_invoiced")
    branch_id = receipts[0].branch_id
    if any(receipt.branch_id != branch_id for receipt in receipts):
        raise RuleViolation("Record one invoice for each branch.")
    ctx.require_branch(branch_id)
    invoice = SupplierInvoice(
        id=new_id(),
        organization_id=ctx.organization_id,
        supplier_id=supplier.id,
        branch_id=branch_id,
        reference=data.reference,
        invoice_date=data.invoice_date,
        due_date=due,
        net=data.net,
        tax=data.tax,
        goods_value=sum((receipt.value for receipt in receipts), ZERO),
        created_by=ctx.user_id,
    )
    ctx.db.add(invoice)
    ctx.db.flush()
    for receipt in receipts:
        receipt.invoice_id = invoice.id
    accounting.post(
        ctx,
        source_type="supplier_invoice",
        source_id=invoice.id,
        branch_id=branch_id,
        reference=invoice.reference,
        description=f"Invoice from {supplier.name}",
        occurred_at=datetime.combine(data.invoice_date, time(12), ctx.timezone),
        lines=[
            debit(chart.GOODS_RECEIVED_NOT_INVOICED, invoice.goods_value),
            debit(chart.PURCHASE_VARIANCE, invoice.net - invoice.goods_value),
            debit(chart.INPUT_TAX, invoice.tax),
            credit(chart.PAYABLE, invoice.net + invoice.tax, supplier_id=supplier.id),
        ],
    )
    record(
        ctx,
        "supplier_invoice.recorded",
        "supplier_invoice",
        invoice.id,
        supplier=supplier.name,
        reference=invoice.reference,
        total=invoice.net + invoice.tax,
    )
    ctx.db.flush()
    return get_invoice(ctx, invoice.id)


def get_invoice(ctx: Context, invoice_id: uuid.UUID) -> InvoiceOutput:
    rows = repository.invoices(ctx.db, ctx.organization_id, invoice_ids=[invoice_id])
    if not rows:
        raise NotFound("Invoice not found.")
    return _describe_invoice(*rows[0])


def _describe_invoice(invoice: SupplierInvoice, name: str, outstanding: Decimal) -> InvoiceOutput:
    return InvoiceOutput(
        **{
            field: getattr(invoice, field)
            for field in InvoiceOutput.model_fields
            if field not in {"supplier_name", "total", "outstanding"}
        },
        supplier_name=name,
        total=invoice.net + invoice.tax,
        outstanding=outstanding,
    )


def list_invoices(ctx: Context, **filters: Any) -> list[InvoiceOutput]:
    rows = repository.invoices(ctx.db, ctx.organization_id, branch_ids=ctx.branch_ids, **filters)
    return [_describe_invoice(*row) for row in rows]


def cancel_invoice(ctx: Context, invoice_id: uuid.UUID, reason: str) -> InvoiceOutput:
    invoice = ctx.db.scalar(
        select(SupplierInvoice)
        .where(
            SupplierInvoice.organization_id == ctx.organization_id,
            SupplierInvoice.id == invoice_id,
        )
        .with_for_update()
    )
    if invoice is None:
        raise NotFound("Invoice not found.")
    ctx.require_branch(invoice.branch_id)
    if invoice.cancelled_at:
        raise Conflict("This invoice was already cancelled.", code="already_cancelled")
    invoice.cancelled_at = datetime.now(UTC)
    for receipt in ctx.db.scalars(
        select(GoodsReceipt).where(
            GoodsReceipt.organization_id == ctx.organization_id,
            GoodsReceipt.invoice_id == invoice.id,
        )
    ):
        receipt.invoice_id = None
    accounting.cancel_source(
        ctx, "supplier_invoice", invoice.id, f"Invoice {invoice.reference} cancelled: {reason}"
    )
    record(ctx, "supplier_invoice.cancelled", "supplier_invoice", invoice.id, reason=reason)
    ctx.db.flush()
    return get_invoice(ctx, invoice.id)


# ---- Payments ----


def pay_supplier(ctx: Context, data: SupplierPaymentInput) -> SupplierPaymentOutput:
    get_branch(ctx, data.branch_id)
    supplier = _supplier(ctx, data.supplier_id)
    if data.shift_id:
        payments.take_from_till(ctx, data.shift_id, data.branch_id, data.method, data.amount)
    now = datetime.now(UTC)
    payment = SupplierPayment(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "supplier_payment", "SPY"),
        supplier_id=supplier.id,
        branch_id=data.branch_id,
        method=data.method,
        amount=data.amount,
        reference=data.reference,
        paid_at=now,
        created_by=ctx.user_id,
    )
    ctx.db.add(payment)
    ctx.db.flush()
    tender = Tender(data.method, -data.amount, data.reference)
    payments.record_payments(
        ctx,
        [tender],
        source_type="supplier_payment",
        source_id=payment.id,
        branch_id=data.branch_id,
        shift_id=data.shift_id,
        occurred_at=now,
    )
    accounting.post(
        ctx,
        source_type="supplier_payment",
        source_id=payment.id,
        branch_id=data.branch_id,
        reference=payment.number,
        description=f"Paid {supplier.name}",
        occurred_at=now,
        lines=[
            debit(chart.PAYABLE, data.amount, supplier_id=supplier.id),
            *payments.payment_lines([tender], None),
        ],
    )
    record(
        ctx,
        "supplier.paid",
        "supplier",
        supplier.id,
        number=payment.number,
        amount=data.amount,
        method=data.method,
    )
    return SupplierPaymentOutput.model_validate(payment)


def cancel_payment(ctx: Context, payment_id: uuid.UUID, reason: str) -> SupplierPaymentOutput:
    payment = ctx.db.scalar(
        select(SupplierPayment)
        .where(
            SupplierPayment.organization_id == ctx.organization_id,
            SupplierPayment.id == payment_id,
        )
        .with_for_update()
    )
    if payment is None:
        raise NotFound("Payment not found.")
    ctx.require_branch(payment.branch_id)
    if payment.cancelled_at:
        raise Conflict("This payment was already cancelled.", code="already_cancelled")
    payment.cancelled_at = datetime.now(UTC)
    payments.record_payments(
        ctx,
        [Tender(payment.method, payment.amount, payment.reference)],
        source_type="supplier_payment_cancelled",
        source_id=payment.id,
        branch_id=payment.branch_id,
        # Money that left a till comes back to the same till if it is still open.
        shift_id=payments.open_shift_of(ctx, "supplier_payment", payment.id),
        occurred_at=payment.cancelled_at,
    )
    accounting.cancel_source(
        ctx, "supplier_payment", payment.id, f"Payment {payment.number} cancelled: {reason}"
    )
    record(ctx, "supplier_payment.cancelled", "supplier_payment", payment.id, reason=reason)
    ctx.db.flush()
    return SupplierPaymentOutput.model_validate(payment)


def list_payments(
    ctx: Context, supplier_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
) -> list[SupplierPaymentOutput]:
    query = select(SupplierPayment).where(
        SupplierPayment.organization_id == ctx.organization_id,
        SupplierPayment.supplier_id == supplier_id,
    )
    if ctx.branch_ids is not None:
        query = query.where(SupplierPayment.branch_id.in_(ctx.branch_ids))
    if cursor:
        query = query.where(SupplierPayment.id < cursor)
    rows = ctx.db.scalars(query.order_by(SupplierPayment.id.desc()).limit(limit))
    return [SupplierPaymentOutput.model_validate(row) for row in rows]


# ---- Returns to suppliers ----


def return_goods(ctx: Context, data: PurchaseReturnInput) -> PurchaseReturnOutput:
    get_branch(ctx, data.branch_id)
    supplier = _supplier(ctx, data.supplier_id)
    _check_tax(ctx, data.credit, data.tax)
    returned = PurchaseReturn(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "purchase_return", "PRT"),
        value=ZERO,
        created_by=ctx.user_id,
        **data.model_dump(),
    )
    # Expired and recalled goods may be sent back, although they may never be sold.
    taken = ledger.take(
        ctx,
        data.branch_id,
        [Taking(data.variant_id, data.quantity, data.batch_id)],
        now_source("purchase_return", "purchase_return", returned.id),
        include_unsellable=True,
    )
    returned.value = sum((piece.value for piece in taken), ZERO)
    ctx.db.add(returned)
    ctx.db.flush()
    accounting.post(
        ctx,
        source_type="purchase_return",
        source_id=returned.id,
        branch_id=data.branch_id,
        reference=returned.number,
        description=f"Goods returned to {supplier.name}",
        lines=[
            debit(chart.PAYABLE, data.credit + data.tax, supplier_id=supplier.id),
            credit(chart.INPUT_TAX, data.tax),
            credit(chart.INVENTORY, returned.value),
            debit(chart.PURCHASE_VARIANCE, returned.value - data.credit),
        ],
    )
    record(
        ctx,
        "goods.returned_to_supplier",
        "purchase_return",
        returned.id,
        number=returned.number,
        reason=data.reason,
        credit=data.credit + data.tax,
    )
    ctx.db.refresh(returned)
    return PurchaseReturnOutput.model_validate(returned)
