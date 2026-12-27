import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import QUANTITY, Base, TenantMixin, tenant_table


class Supplier(TenantMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = tenant_table(
        CheckConstraint("payment_days BETWEEN 0 AND 365", name="payment_days"),
        CheckConstraint("lead_days BETWEEN 0 AND 365", name="lead_days"),
        UniqueConstraint("organization_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(320))
    tax_number: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    # How long after an invoice payment is due.
    payment_days: Mapped[int] = mapped_column(default=0)
    # How long deliveries take, until there are real deliveries to measure.
    lead_days: Mapped[int | None]
    is_active: Mapped[bool] = mapped_column(default=True)


class PurchaseOrder(TenantMixin, Base):
    __tablename__ = "purchase_orders"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint(
            "status IN ('draft', 'ordered', 'part_received', 'received', 'cancelled')",
            name="status",
        ),
        links={"supplier_id": "suppliers", "branch_id": "branches"},
    )

    number: Mapped[str] = mapped_column(String(30))
    supplier_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(20))
    ordered_at: Mapped[datetime | None]
    first_received_at: Mapped[datetime | None]
    expected_on: Mapped[date | None]
    note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None]

    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        order_by="PurchaseOrderLine.id", cascade="all, delete-orphan"
    )


class PurchaseOrderLine(TenantMixin, Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = tenant_table(
        CheckConstraint("quantity > 0 AND units > 0", name="quantity"),
        CheckConstraint("received >= 0", name="received"),
        CheckConstraint("unit_cost >= 0", name="unit_cost"),
        links={"order_id": "purchase_orders", "pack_id": "packs", "variant_id": "variants"},
    )

    order_id: Mapped[uuid.UUID]
    pack_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    label: Mapped[str] = mapped_column(String(350))
    # Quantities and costs are per pack. ``units`` is how many of the smallest unit one pack holds.
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    units: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost: Mapped[Decimal]
    received: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))


class GoodsReceipt(TenantMixin, Base):
    __tablename__ = "goods_receipts"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        Index(None, "organization_id", "received_at"),
        links={
            "supplier_id": "suppliers",
            "branch_id": "branches",
            "order_id": "purchase_orders",
            "invoice_id": "supplier_invoices",
        },
    )

    number: Mapped[str] = mapped_column(String(30))
    supplier_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID | None]
    invoice_id: Mapped[uuid.UUID | None]
    delivery_note: Mapped[str | None] = mapped_column(String(100))
    received_at: Mapped[datetime]
    value: Mapped[Decimal]
    created_by: Mapped[uuid.UUID | None]


class GoodsReceiptLine(TenantMixin, Base):
    __tablename__ = "goods_receipt_lines"
    __table_args__ = tenant_table(
        CheckConstraint("quantity > 0 AND units > 0", name="quantity"),
        links={
            "receipt_id": "goods_receipts",
            "order_line_id": "purchase_order_lines",
            "pack_id": "packs",
            "variant_id": "variants",
            "batch_id": "batches",
        },
    )

    receipt_id: Mapped[uuid.UUID]
    order_line_id: Mapped[uuid.UUID | None]
    pack_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    label: Mapped[str] = mapped_column(String(350))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    units: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost: Mapped[Decimal]
    value: Mapped[Decimal]


class SupplierInvoice(TenantMixin, Base):
    __tablename__ = "supplier_invoices"
    __table_args__ = tenant_table(
        CheckConstraint("net >= 0 AND tax >= 0 AND net + tax > 0", name="amounts"),
        Index(
            "uq_supplier_invoices_reference",
            "organization_id",
            "supplier_id",
            "reference",
            unique=True,
            postgresql_where="cancelled_at IS NULL",
        ),
        links={"supplier_id": "suppliers", "branch_id": "branches"},
    )

    supplier_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    # The number printed on the supplier's invoice.
    reference: Mapped[str] = mapped_column(String(100))
    invoice_date: Mapped[date]
    due_date: Mapped[date]
    net: Mapped[Decimal]
    tax: Mapped[Decimal]
    # What the goods were recorded at when they arrived.
    goods_value: Mapped[Decimal]
    cancelled_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None]


class SupplierPayment(TenantMixin, Base):
    __tablename__ = "supplier_payments"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("amount > 0", name="amount"),
        links={"supplier_id": "suppliers", "branch_id": "branches"},
    )

    number: Mapped[str] = mapped_column(String(30))
    supplier_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    method: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal]
    reference: Mapped[str | None] = mapped_column(String(100))
    paid_at: Mapped[datetime]
    cancelled_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None]


class PurchaseReturn(TenantMixin, Base):
    """Goods sent back to a supplier, and what the supplier takes off the bill for them."""

    __tablename__ = "purchase_returns"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("credit >= 0 AND tax >= 0", name="amounts"),
        links={
            "supplier_id": "suppliers",
            "branch_id": "branches",
            "variant_id": "variants",
            "batch_id": "batches",
        },
    )

    number: Mapped[str] = mapped_column(String(30))
    supplier_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal]
    credit: Mapped[Decimal]
    tax: Mapped[Decimal]
    reason: Mapped[str] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None]
