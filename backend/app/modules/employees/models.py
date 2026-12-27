import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class Employee(TenantMixin, Base):
    """Someone who works here. They may or may not also be able to sign in."""

    __tablename__ = "employees"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "membership_id"),
        links={"branch_id": "branches", "membership_id": "memberships"},
    )

    full_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(50))
    branch_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID | None]
    started_on: Mapped[date | None]
    ended_on: Mapped[date | None]
    note: Mapped[str | None] = mapped_column(String(1000))


class Attendance(TenantMixin, Base):
    __tablename__ = "attendance"
    __table_args__ = tenant_table(
        CheckConstraint("ended_at > started_at", name="order"),
        Index(
            "uq_attendance_open",
            "organization_id",
            "employee_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index(None, "organization_id", "started_at"),
        links={"employee_id": "employees", "branch_id": "branches"},
    )

    employee_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    is_corrected: Mapped[bool] = mapped_column(default=False)
