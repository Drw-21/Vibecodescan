import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import RATE, Base, TenantMixin, tenant_table


class ForecastRun(TenantMixin, Base):
    """One forecast, how well its method did on unseen days, and later what really happened."""

    __tablename__ = "forecast_runs"
    __table_args__ = tenant_table(
        CheckConstraint("subject IN ('sales', 'cash', 'demand')", name="subject"),
        CheckConstraint("(status = 'ready') = (total IS NOT NULL)", name="status"),
        Index(None, "organization_id", "subject", "horizon", "data_until"),
        links={"branch_id": "branches", "variant_id": "variants"},
    )

    # "sales" and "cash" are money. "demand" is a quantity in the item's smallest unit.
    subject: Mapped[str] = mapped_column(String(20))
    # Empty for the whole business.
    branch_id: Mapped[uuid.UUID | None]
    variant_id: Mapped[uuid.UUID | None]
    horizon: Mapped[int]
    data_from: Mapped[date | None]
    data_until: Mapped[date]
    status: Mapped[str] = mapped_column(String(20))
    # Why there is no forecast.
    reason: Mapped[str | None] = mapped_column(String(300))
    model: Mapped[str | None] = mapped_column(String(50))
    model_version: Mapped[str] = mapped_column(String(50))
    is_simple: Mapped[bool | None]
    total: Mapped[Decimal | None]
    low: Mapped[Decimal | None]
    high: Mapped[Decimal | None]
    # Each day as [date, value, low, high], with amounts as text.
    days: Mapped[list[list[str]] | None] = mapped_column(JSONB)
    checks: Mapped[int | None]
    error: Mapped[Decimal | None] = mapped_column(RATE)
    simple_error: Mapped[Decimal | None] = mapped_column(RATE)
    actual: Mapped[Decimal | None]
    scored_at: Mapped[datetime | None]


class Anomaly(TenantMixin, Base):
    """Something outside its usual range, with the records to look at."""

    __tablename__ = "anomalies"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "key"),
        CheckConstraint("status IN ('open', 'explained', 'problem')", name="status"),
        Index(None, "organization_id", "status", "id"),
        links={"branch_id": "branches"},
    )

    # Names what was checked and when, so checking again does not report it twice.
    key: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))
    branch_id: Mapped[uuid.UUID | None]
    happened_on: Mapped[date]
    title: Mapped[str] = mapped_column(String(300))
    # "money", "quantity" or "share".
    measure: Mapped[str] = mapped_column(String(20))
    value: Mapped[Decimal]
    usual: Mapped[Decimal]
    usual_low: Mapped[Decimal]
    usual_high: Mapped[Decimal]
    # Up to 20 records: {"type", "id", "label", "amount"}.
    records: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="open")
    note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None]
    reviewed_at: Mapped[datetime | None]
