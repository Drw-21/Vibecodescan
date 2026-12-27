import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class Expense(TenantMixin, Base):
    __tablename__ = "expenses"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("net >= 0 AND tax >= 0 AND net + tax > 0", name="amounts"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')", name="status"
        ),
        Index(None, "organization_id", "spent_on"),
        links={"branch_id": "branches", "account_id": "accounts", "shift_id": "shifts"},
    )

    number: Mapped[str] = mapped_column(String(30))
    branch_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID]
    shift_id: Mapped[uuid.UUID | None]
    description: Mapped[str] = mapped_column(String(300))
    paid_to: Mapped[str | None] = mapped_column(String(200))
    spent_on: Mapped[date]
    net: Mapped[Decimal]
    tax: Mapped[Decimal]
    method: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))
    created_by: Mapped[uuid.UUID | None]
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]
