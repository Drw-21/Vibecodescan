import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import RATE, Base, TenantMixin, tenant_table


class TaxCode(TenantMixin, Base):
    """A kind of tax treatment. The rates live in ``tax_rates``, never in the code."""

    __tablename__ = "tax_codes"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "name"),
        CheckConstraint("kind IN ('taxable', 'zero_rated', 'exempt')", name="kind"),
        Index(
            "uq_tax_codes_default",
            "organization_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20))
    is_default: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)


class TaxRate(TenantMixin, Base):
    """A rate and the day it started. Old sales keep the rate of their own day."""

    __tablename__ = "tax_rates"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "tax_code_id", "valid_from"),
        CheckConstraint("rate BETWEEN 0 AND 1", name="rate"),
        links={"tax_code_id": "tax_codes"},
    )

    tax_code_id: Mapped[uuid.UUID]
    rate: Mapped[Decimal] = mapped_column(RATE)
    valid_from: Mapped[date]
