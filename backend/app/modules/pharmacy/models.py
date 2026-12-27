import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import QUANTITY, Base, TenantMixin, tenant_table


class MedicineClass(TenantMixin, Base):
    """How a group of medicines may be sold. The owner sets these to match the law."""

    __tablename__ = "medicine_classes"
    __table_args__ = tenant_table(UniqueConstraint("organization_id", "name"))

    name: Mapped[str] = mapped_column(String(100))
    needs_prescription: Mapped[bool]
    needs_pharmacist: Mapped[bool]
    in_register: Mapped[bool]


class Medicine(TenantMixin, Base):
    """What a product is, when it is a medicine."""

    __tablename__ = "medicines"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "product_id"),
        links={"product_id": "products", "class_id": "medicine_classes"},
    )

    product_id: Mapped[uuid.UUID]
    class_id: Mapped[uuid.UUID]
    generic_name: Mapped[str] = mapped_column(String(200))
    strength: Mapped[str | None] = mapped_column(String(100))
    dosage_form: Mapped[str | None] = mapped_column(String(100))
    manufacturer: Mapped[str | None] = mapped_column(String(200))
    registration_number: Mapped[str | None] = mapped_column(String(100))


class Prescription(TenantMixin, Base):
    """A copy of what a prescriber wrote. The software never suggests its contents."""

    __tablename__ = "prescriptions"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("status IN ('open', 'completed', 'cancelled')", name="status"),
        links={"branch_id": "branches", "customer_id": "customers"},
    )

    number: Mapped[str] = mapped_column(String(30))
    branch_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID | None]
    patient_name: Mapped[str] = mapped_column(String(200))
    patient_phone: Mapped[str | None] = mapped_column(String(50))
    prescriber_name: Mapped[str] = mapped_column(String(200))
    prescriber_registration: Mapped[str | None] = mapped_column(String(100))
    issued_on: Mapped[date]
    valid_until: Mapped[date | None]
    note: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_by: Mapped[uuid.UUID | None]


class PrescriptionLine(TenantMixin, Base):
    __tablename__ = "prescription_lines"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "prescription_id", "variant_id"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("dispensed BETWEEN 0 AND quantity", name="dispensed"),
        links={"prescription_id": "prescriptions", "variant_id": "variants"},
    )

    prescription_id: Mapped[uuid.UUID]
    variant_id: Mapped[uuid.UUID]
    label: Mapped[str] = mapped_column(String(350))
    unit: Mapped[str] = mapped_column(String(30))
    # In the smallest unit, such as tablets.
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    dispensed: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))
    # Copied from the prescription, word for word.
    directions: Mapped[str | None] = mapped_column(String(500))


class Dispensing(TenantMixin, Base):
    """The register of restricted medicines. Rows are only ever added; returns are negative."""

    __tablename__ = "dispensings"
    __table_args__ = tenant_table(
        CheckConstraint("quantity <> 0", name="quantity"),
        Index(None, "organization_id", "occurred_at"),
        links={
            "branch_id": "branches",
            "sale_id": "sales",
            "sale_line_id": "sale_lines",
            "class_id": "medicine_classes",
            "prescription_id": "prescriptions",
        },
    )

    branch_id: Mapped[uuid.UUID]
    sale_id: Mapped[uuid.UUID]
    sale_line_id: Mapped[uuid.UUID]
    class_id: Mapped[uuid.UUID]
    prescription_id: Mapped[uuid.UUID | None]
    label: Mapped[str] = mapped_column(String(350))
    unit: Mapped[str] = mapped_column(String(30))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    batch_numbers: Mapped[str | None] = mapped_column(String(500))
    in_register: Mapped[bool]
    # The membership of the pharmacist. Empty if nobody had to approve, or nobody did.
    approved_by: Mapped[uuid.UUID | None]
    # What the class asked for that was missing, which can happen only in sales made offline.
    missing: Mapped[str | None] = mapped_column(String(200))
    occurred_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]


class Recall(TenantMixin, Base):
    __tablename__ = "recalls"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "number"),
        CheckConstraint("status IN ('open', 'closed')", name="status"),
    )

    number: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str] = mapped_column(Text)
    # The notice from the manufacturer or the regulator.
    reference: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="open")
    outcome: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None]


class RecallBatch(TenantMixin, Base):
    __tablename__ = "recall_batches"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "recall_id", "batch_id"),
        links={"recall_id": "recalls", "batch_id": "batches"},
    )

    recall_id: Mapped[uuid.UUID]
    batch_id: Mapped[uuid.UUID]
