import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class Shift(TenantMixin, Base):
    """One period at a till, from counting the float to counting the drawer."""

    __tablename__ = "shifts"
    __table_args__ = tenant_table(
        Index(
            "uq_shifts_open_device",
            "organization_id",
            "device_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        CheckConstraint("opening_float >= 0", name="opening_float"),
        CheckConstraint("counted_cash >= 0", name="counted_cash"),
        links={"branch_id": "branches", "device_id": "devices"},
    )

    branch_id: Mapped[uuid.UUID]
    device_id: Mapped[uuid.UUID]
    opened_by: Mapped[uuid.UUID | None]
    opened_at: Mapped[datetime]
    opening_float: Mapped[Decimal]
    closed_by: Mapped[uuid.UUID | None]
    closed_at: Mapped[datetime | None]
    expected_cash: Mapped[Decimal | None]
    counted_cash: Mapped[Decimal | None]
    note: Mapped[str | None] = mapped_column(String(500))


class Payment(TenantMixin, Base):
    """Money received (positive) or given back (negative). Rows are only ever added.

    ``is_verified`` is true only when a payment provider confirmed the money. Everything a
    person types in, including mobile money, stays false.
    """

    __tablename__ = "payments"
    __table_args__ = tenant_table(
        CheckConstraint("amount <> 0", name="amount"),
        Index(None, "organization_id", "source_type", "source_id"),
        Index(None, "organization_id", "occurred_at"),
        links={"branch_id": "branches", "shift_id": "shifts"},
    )

    branch_id: Mapped[uuid.UUID]
    shift_id: Mapped[uuid.UUID | None]
    source_type: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[uuid.UUID]
    method: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal]
    reference: Mapped[str | None] = mapped_column(String(100))
    is_verified: Mapped[bool] = mapped_column(default=False)
    occurred_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]


class CashMovement(TenantMixin, Base):
    """Cash put into or taken out of a till for reasons other than a sale."""

    __tablename__ = "cash_movements"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("amount > 0", name="amount"),
        CheckConstraint("kind IN ('to_bank', 'from_bank', 'to_owner')", name="kind"),
        links={"shift_id": "shifts"},
    )

    number: Mapped[str] = mapped_column(String(30))
    shift_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal]
    note: Mapped[str | None] = mapped_column(String(500))
