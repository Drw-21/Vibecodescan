import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TenantMixin, tenant_table

ACCOUNT_TYPES = ("asset", "liability", "equity", "income", "expense")


class Account(TenantMixin, Base):
    """One line of the chart of accounts. ``system_key`` marks those the software posts to."""

    __tablename__ = "accounts"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "code"),
        UniqueConstraint("organization_id", "system_key"),
        CheckConstraint(f"type IN {ACCOUNT_TYPES}", name="type"),
    )

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(20))
    system_key: Mapped[str | None] = mapped_column(String(50))
    # Matches detailed records, such as stock. Only the software may post to it.
    is_control: Mapped[bool] = mapped_column(default=False)
    # Kept for years, such as a vehicle or a bank loan. Decides its place in the cash flow.
    is_long_term: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)


class AccountingLock(TenantMixin, Base):
    """Books are closed up to and including this date."""

    __tablename__ = "accounting_locks"
    __table_args__ = tenant_table(UniqueConstraint("organization_id"))

    closed_through: Mapped[date]


class JournalEntry(TenantMixin, Base):
    __tablename__ = "journal_entries"
    __table_args__ = tenant_table(
        # One event is posted once. A reversal's source is the entry it reverses.
        UniqueConstraint("organization_id", "source_type", "source_id"),
        Index(None, "organization_id", "entry_date", "id"),
        links={"branch_id": "branches"},
    )

    entry_date: Mapped[date]
    occurred_at: Mapped[datetime]
    branch_id: Mapped[uuid.UUID | None]
    source_type: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[uuid.UUID]
    reference: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None]

    lines: Mapped[list["JournalLine"]] = relationship(
        order_by="JournalLine.id", viewonly=True, lazy="raise"
    )


class JournalLine(TenantMixin, Base):
    __tablename__ = "journal_lines"
    __table_args__ = tenant_table(
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)", name="one_side"
        ),
        links={
            "entry_id": "journal_entries",
            "account_id": "accounts",
            "customer_id": "customers",
            "supplier_id": "suppliers",
        },
    )

    entry_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID]
    debit: Mapped[Decimal] = mapped_column(server_default=text("0"))
    credit: Mapped[Decimal] = mapped_column(server_default=text("0"))
    memo: Mapped[str | None] = mapped_column(String(500))
    # Who owes, for the account "Owed by customers".
    customer_id: Mapped[uuid.UUID | None]
    # Who is owed, for the account "Owed to suppliers".
    supplier_id: Mapped[uuid.UUID | None]
