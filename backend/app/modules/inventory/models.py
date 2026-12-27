import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import QUANTITY, Base, TenantMixin, tenant_table

UNIT_COST = Numeric(19, 6)


class Batch(TenantMixin, Base):
    __tablename__ = "batches"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "variant_id", "number"),
        CheckConstraint("status IN ('ok', 'quarantined', 'recalled')", name="status"),
        Index(None, "organization_id", "expiry_date"),
        links={"variant_id": "variants"},
    )

    variant_id: Mapped[uuid.UUID]
    number: Mapped[str] = mapped_column(String(60))
    # The last day it may be used.
    expiry_date: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(20), default="ok")


class StockBalance(TenantMixin, Base):
    """How much of each batch is at each branch. No batch means the stock has none, or that
    more was sold offline than was recorded."""

    __tablename__ = "stock_balances"
    __table_args__ = tenant_table(
        UniqueConstraint(
            "organization_id",
            "branch_id",
            "variant_id",
            "batch_id",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("batch_id IS NULL OR quantity >= 0", name="batch_not_negative"),
        links={"branch_id": "branches", "variant_id": "variants", "batch_id": "batches"},
    )

    branch_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))


class StockCost(TenantMixin, Base):
    """Total quantity and value per branch and variant. Value divided by quantity is the
    weighted average cost. This row is locked while stock moves."""

    __tablename__ = "stock_costs"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "branch_id", "variant_id"),
        links={"branch_id": "branches", "variant_id": "variants"},
    )

    branch_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))
    value: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    last_unit_cost: Mapped[Decimal] = mapped_column(UNIT_COST, default=Decimal("0"))


class StockMovement(TenantMixin, Base):
    """The stock ledger. Rows are only ever added."""

    __tablename__ = "stock_movements"
    __table_args__ = tenant_table(
        Index(None, "organization_id", "branch_id", "variant_id", "id"),
        Index(None, "organization_id", "source_type", "source_id"),
        Index(None, "organization_id", "occurred_at"),
        links={"branch_id": "branches", "variant_id": "variants", "batch_id": "batches"},
    )

    branch_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    kind: Mapped[str] = mapped_column(String(30))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal]
    source_type: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[uuid.UUID]
    occurred_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]


class StockAdjustment(TenantMixin, Base):
    __tablename__ = "stock_adjustments"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("status IN ('pending', 'posted', 'rejected')", name="status"),
        links={"branch_id": "branches"},
    )

    branch_id: Mapped[uuid.UUID]
    number: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    requested_by: Mapped[uuid.UUID | None]
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]

    lines: Mapped[list["StockAdjustmentLine"]] = relationship(
        order_by="StockAdjustmentLine.id", viewonly=True, lazy="raise"
    )


class StockAdjustmentLine(TenantMixin, Base):
    __tablename__ = "stock_adjustment_lines"
    __table_args__ = tenant_table(
        links={
            "adjustment_id": "stock_adjustments",
            "variant_id": "variants",
            "batch_id": "batches",
        },
    )

    adjustment_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    # Positive adds stock and negative removes it.
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    counted: Mapped[Decimal | None] = mapped_column(QUANTITY)
    unit_cost: Mapped[Decimal | None] = mapped_column(UNIT_COST)


class StockTransfer(TenantMixin, Base):
    __tablename__ = "stock_transfers"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("status IN ('in_transit', 'received', 'cancelled')", name="status"),
        CheckConstraint("from_branch_id <> to_branch_id", name="different_branches"),
        links={"from_branch_id": "branches", "to_branch_id": "branches"},
    )

    number: Mapped[str] = mapped_column(String(30))
    from_branch_id: Mapped[uuid.UUID]
    to_branch_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(20), default="in_transit")
    note: Mapped[str | None] = mapped_column(String(500))
    sent_by: Mapped[uuid.UUID | None]
    received_by: Mapped[uuid.UUID | None]
    received_at: Mapped[datetime | None]

    lines: Mapped[list["StockTransferLine"]] = relationship(
        order_by="StockTransferLine.id", viewonly=True, lazy="raise"
    )


class StockTransferLine(TenantMixin, Base):
    __tablename__ = "stock_transfer_lines"
    __table_args__ = tenant_table(
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("received BETWEEN 0 AND quantity", name="received"),
        links={"transfer_id": "stock_transfers", "variant_id": "variants", "batch_id": "batches"},
    )

    transfer_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID | None]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    value: Mapped[Decimal]
    received: Mapped[Decimal | None] = mapped_column(QUANTITY)
