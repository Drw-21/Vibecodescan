import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class Customer(TenantMixin, Base):
    __tablename__ = "customers"
    __table_args__ = tenant_table(
        CheckConstraint("credit_limit >= 0", name="credit_limit"),
        CheckConstraint("loyalty_points >= 0", name="loyalty_points"),
        Index(None, "organization_id", "name", "id"),
        Index(None, "organization_id", "phone"),
    )

    name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(320))
    tax_number: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    # How much they may owe. Zero means they cannot buy on credit.
    credit_limit: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    loyalty_points: Mapped[int] = mapped_column(default=0)
    is_active: Mapped[bool] = mapped_column(default=True)
    erased_at: Mapped[datetime | None]


class LoyaltyMovement(TenantMixin, Base):
    """Points earned and used. Rows are only ever added."""

    __tablename__ = "loyalty_movements"
    __table_args__ = tenant_table(
        CheckConstraint("points <> 0", name="points"), links={"customer_id": "customers"}
    )

    customer_id: Mapped[uuid.UUID]
    points: Mapped[int]
    source_type: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[uuid.UUID]


class CustomerPayment(TenantMixin, Base):
    """Money a customer pays towards what they owe."""

    __tablename__ = "customer_payments"
    __table_args__ = tenant_table(
        CheckConstraint("amount > 0", name="amount"),
        links={"customer_id": "customers", "branch_id": "branches"},
    )

    number: Mapped[str] = mapped_column(String(30))
    customer_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    amount: Mapped[Decimal]
    created_by: Mapped[uuid.UUID | None]
