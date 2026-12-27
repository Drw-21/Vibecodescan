import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import RATE, Base, IdMixin, TenantMixin, tenant_table


class Organization(IdMixin, Base):
    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_code"),
        CheckConstraint("fiscal_year_start_month BETWEEN 1 AND 12", name="fiscal_month"),
        CheckConstraint("cashier_discount_limit BETWEEN 0 AND 1", name="discount_limit"),
        CheckConstraint("offline_limit_hours BETWEEN 1 AND 168", name="offline_limit"),
    )

    name: Mapped[str] = mapped_column(String(200))
    legal_name: Mapped[str | None] = mapped_column(String(200))
    tax_number: Mapped[str | None] = mapped_column(String(50))
    industry: Mapped[str] = mapped_column(String(50), default="general_retail")
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str] = mapped_column(String(2), default="UG")
    currency: Mapped[str] = mapped_column(String(3), default="UGX")
    timezone: Mapped[str] = mapped_column(String(64), default="Africa/Kampala")
    locale: Mapped[str] = mapped_column(String(20), default="en-UG")
    fiscal_year_start_month: Mapped[int] = mapped_column(default=7)
    tax_registered: Mapped[bool] = mapped_column(default=False)
    prices_include_tax: Mapped[bool] = mapped_column(default=True)
    receipt_footer: Mapped[str | None] = mapped_column(String(500))
    # The largest discount a cashier may give without a manager (0.05 = 5%).
    cashier_discount_limit: Mapped[Decimal] = mapped_column(RATE, default=Decimal("0.05"))
    offline_limit_hours: Mapped[int] = mapped_column(default=72)
    pharmacy_enabled: Mapped[bool] = mapped_column(default=False)
    attendance_enabled: Mapped[bool] = mapped_column(default=False)
    # Lets the business analyst send summary figures to an outside AI service.
    analyst_enabled: Mapped[bool] = mapped_column(default=False)
    # Money spent to earn one loyalty point, and what one point is worth. Zero switches it off.
    loyalty_spend_per_point: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    loyalty_point_value: Mapped[Decimal] = mapped_column(default=Decimal("0"))


class Branch(TenantMixin, Base):
    __tablename__ = "branches"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "code"),
        CheckConstraint("code ~ '^[A-Z0-9]{2,8}$'", name="code_format"),
    )

    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(8))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(default=True)


class Device(TenantMixin, Base):
    """A till. Receipt numbers hold the branch and till codes, so tills never share a number."""

    __tablename__ = "devices"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "branch_id", "code"),
        CheckConstraint("code ~ '^[A-Z0-9]{2,8}$'", name="code_format"),
        links={"branch_id": "branches"},
    )

    branch_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(8))
    is_active: Mapped[bool] = mapped_column(default=True)
