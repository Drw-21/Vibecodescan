import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.accounting.models import JournalLine
from app.modules.catalog.repository import contains
from app.modules.purchasing.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierInvoice,
)


def find_suppliers(
    db: Session,
    organization_id: uuid.UUID,
    *,
    search: str | None,
    cursor: str | None,
    limit: int,
) -> list[Supplier]:
    query = select(Supplier).where(Supplier.organization_id == organization_id)
    for word in (search or "").split():
        query = query.where(
            or_(Supplier.name.ilike(contains(word)), Supplier.phone.ilike(contains(word)))
        )
    if cursor:
        after = select(Supplier.name).where(
            Supplier.organization_id == organization_id, Supplier.id == uuid.UUID(cursor)
        )
        query = query.where(Supplier.name > after.scalar_subquery())
    return list(db.scalars(query.order_by(Supplier.name).limit(limit)))


def lead_times(db: Session, organization_id: uuid.UUID) -> dict[uuid.UUID, tuple[Decimal, int]]:
    """Average days from placing an order to its first delivery, over the last year."""
    days = func.extract("epoch", PurchaseOrder.first_received_at - PurchaseOrder.ordered_at)
    rows = db.execute(
        select(
            PurchaseOrder.supplier_id,
            func.round(func.avg(days) / 86400, 1),
            func.count(),
        )
        .where(
            PurchaseOrder.organization_id == organization_id,
            PurchaseOrder.first_received_at.is_not(None),
            PurchaseOrder.ordered_at > func.now() - func.make_interval(1),
        )
        .group_by(PurchaseOrder.supplier_id)
    )
    return {supplier_id: (average, count) for supplier_id, average, count in rows}


def on_order(
    db: Session, organization_id: uuid.UUID, branch_id: uuid.UUID
) -> dict[uuid.UUID, Decimal]:
    """Quantity still to arrive, in the smallest unit."""
    left = func.greatest(PurchaseOrderLine.quantity - PurchaseOrderLine.received, 0)
    rows = db.execute(
        select(PurchaseOrderLine.variant_id, func.sum(left * PurchaseOrderLine.units))
        .join(
            PurchaseOrder,
            (PurchaseOrder.organization_id == PurchaseOrderLine.organization_id)
            & (PurchaseOrder.id == PurchaseOrderLine.order_id),
        )
        .where(
            PurchaseOrder.organization_id == organization_id,
            PurchaseOrder.branch_id == branch_id,
            PurchaseOrder.status.in_(["ordered", "part_received"]),
        )
        .group_by(PurchaseOrderLine.variant_id)
    )
    return {variant_id: quantity for variant_id, quantity in rows if quantity > 0}


def invoices(
    db: Session,
    organization_id: uuid.UUID,
    *,
    supplier_id: uuid.UUID | None = None,
    invoice_ids: Iterable[uuid.UUID] | None = None,
    branch_ids: Iterable[uuid.UUID] | None = None,
    unpaid_only: bool = False,
    cursor: uuid.UUID | None = None,
    limit: int = 200,
) -> list[tuple[SupplierInvoice, str, Decimal]]:
    """Invoices with the supplier's name and what is still unpaid.

    Payments and returns settle the invoices that are due first. ``settled`` is everything taken
    off a supplier's account; an invoice is unpaid as far as the running total passes it.
    """
    total = SupplierInvoice.net + SupplierInvoice.tax
    live = SupplierInvoice.cancelled_at.is_(None)
    owed = (
        select(
            JournalLine.supplier_id,
            func.sum(JournalLine.credit - JournalLine.debit).label("balance"),
        )
        .where(JournalLine.organization_id == organization_id, JournalLine.supplier_id.is_not(None))
        .group_by(JournalLine.supplier_id)
        .subquery()
    )
    everything = func.sum(total).over(partition_by=SupplierInvoice.supplier_id)
    running = func.sum(total).over(
        partition_by=SupplierInvoice.supplier_id,
        order_by=(SupplierInvoice.due_date, SupplierInvoice.id),
    )
    settled = everything - func.coalesce(owed.c.balance, 0)
    ranked = (
        select(
            SupplierInvoice.id,
            func.least(total, func.greatest(running - settled, 0)).label("outstanding"),
        )
        .outerjoin(owed, owed.c.supplier_id == SupplierInvoice.supplier_id)
        .where(SupplierInvoice.organization_id == organization_id, live)
        .subquery()
    )
    outstanding = func.coalesce(ranked.c.outstanding, 0)
    query: Any = (
        select(SupplierInvoice, Supplier.name, outstanding)
        .join(
            Supplier,
            (Supplier.organization_id == SupplierInvoice.organization_id)
            & (Supplier.id == SupplierInvoice.supplier_id),
        )
        .outerjoin(ranked, ranked.c.id == SupplierInvoice.id)
        .where(SupplierInvoice.organization_id == organization_id)
    )
    if supplier_id:
        query = query.where(SupplierInvoice.supplier_id == supplier_id)
    if invoice_ids is not None:
        query = query.where(SupplierInvoice.id.in_(list(invoice_ids)))
    if branch_ids is not None:
        query = query.where(SupplierInvoice.branch_id.in_(list(branch_ids)))
    if unpaid_only:
        query = query.where(outstanding > 0)
    if cursor:
        query = query.where(SupplierInvoice.id < cursor)
    rows = db.execute(query.order_by(SupplierInvoice.id.desc()).limit(limit))
    return [(invoice, name, unpaid) for invoice, name, unpaid in rows]


def supplier_prices(
    db: Session, organization_id: uuid.UUID, variant_id: uuid.UUID, limit: int
) -> list[tuple[GoodsReceiptLine, GoodsReceipt, str]]:
    rows = db.execute(
        select(GoodsReceiptLine, GoodsReceipt, Supplier.name)
        .join(
            GoodsReceipt,
            (GoodsReceipt.organization_id == GoodsReceiptLine.organization_id)
            & (GoodsReceipt.id == GoodsReceiptLine.receipt_id),
        )
        .join(
            Supplier,
            (Supplier.organization_id == GoodsReceipt.organization_id)
            & (Supplier.id == GoodsReceipt.supplier_id),
        )
        .where(
            GoodsReceiptLine.organization_id == organization_id,
            GoodsReceiptLine.variant_id == variant_id,
        )
        .order_by(GoodsReceiptLine.id.desc())
        .limit(limit)
    )
    return [(line, receipt, name) for line, receipt, name in rows]
