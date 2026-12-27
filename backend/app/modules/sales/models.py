import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import QUANTITY, RATE, Base, TenantMixin, tenant_table


class Sale(TenantMixin, Base):
    __tablename__ = "sales"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("total >= 0 AND net >= 0 AND tax >= 0", name="amounts"),
        CheckConstraint("returned_total BETWEEN 0 AND total", name="returned_total"),
        Index(None, "organization_id", "branch_id", "occurred_at"),
        Index(None, "organization_id", "occurred_at"),
        links={"branch_id": "branches", "shift_id": "shifts", "customer_id": "customers"},
    )

    number: Mapped[str] = mapped_column(String(40))
    branch_id: Mapped[uuid.UUID]
    shift_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID | None]
    occurred_at: Mapped[datetime]
    discount: Mapped[Decimal]
    net: Mapped[Decimal]
    tax: Mapped[Decimal]
    total: Mapped[Decimal]
    cost: Mapped[Decimal]
    tendered: Mapped[Decimal]
    change: Mapped[Decimal]
    returned_total: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    points_earned: Mapped[int] = mapped_column(default=0)
    note: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None]
    # The membership that approved a large discount or extra credit.
    approved_by: Mapped[uuid.UUID | None]
    is_offline: Mapped[bool] = mapped_column(default=False)

    lines: Mapped[list["SaleLine"]] = relationship(
        order_by="SaleLine.id", viewonly=True, lazy="raise"
    )


class SaleLine(TenantMixin, Base):
    __tablename__ = "sale_lines"
    __table_args__ = tenant_table(
        CheckConstraint("quantity > 0 AND units > 0", name="quantity"),
        CheckConstraint("returned BETWEEN 0 AND quantity", name="returned"),
        links={
            "sale_id": "sales",
            "pack_id": "packs",
            "variant_id": "variants",
            "tax_code_id": "tax_codes",
        },
    )

    sale_id: Mapped[uuid.UUID]
    pack_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    # The name as it was sold, so old receipts never change.
    label: Mapped[str] = mapped_column(String(350))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    # Quantity in the smallest unit.
    units: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_price: Mapped[Decimal]
    discount: Mapped[Decimal]
    tax_code_id: Mapped[uuid.UUID]
    tax_rate: Mapped[Decimal] = mapped_column(RATE)
    net: Mapped[Decimal]
    tax: Mapped[Decimal]
    total: Mapped[Decimal]
    cost: Mapped[Decimal]
    returned: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))
    returned_total: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    returned_tax: Mapped[Decimal] = mapped_column(default=Decimal("0"))


class SaleLineBatch(TenantMixin, Base):
    """Which batches a line came from, for returns and recalls."""

    __tablename__ = "sale_line_batches"
    __table_args__ = tenant_table(
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("restocked BETWEEN 0 AND quantity", name="restocked"),
        links={"sale_line_id": "sale_lines", "batch_id": "batches"},
    )

    sale_line_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal]
    restocked: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))


class SaleReturn(TenantMixin, Base):
    __tablename__ = "sale_returns"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        Index(None, "organization_id", "occurred_at"),
        links={"sale_id": "sales", "branch_id": "branches", "shift_id": "shifts"},
    )

    number: Mapped[str] = mapped_column(String(40))
    sale_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    shift_id: Mapped[uuid.UUID | None]
    occurred_at: Mapped[datetime]
    reason: Mapped[str] = mapped_column(String(500))
    net: Mapped[Decimal]
    tax: Mapped[Decimal]
    total: Mapped[Decimal]
    # The cost of the goods put back on the shelf.
    cost: Mapped[Decimal]
    created_by: Mapped[uuid.UUID | None]
    approved_by: Mapped[uuid.UUID | None]


class SaleReturnLine(TenantMixin, Base):
    __tablename__ = "sale_return_lines"
    __table_args__ = tenant_table(
        CheckConstraint("quantity > 0", name="quantity"),
        links={"return_id": "sale_returns", "sale_line_id": "sale_lines"},
    )

    return_id: Mapped[uuid.UUID]
    sale_line_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    net: Mapped[Decimal]
    tax: Mapped[Decimal]
    total: Mapped[Decimal]
    cost: Mapped[Decimal]
    restocked: Mapped[bool]
