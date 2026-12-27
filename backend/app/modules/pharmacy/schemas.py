import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import Field

from app.core.money import PositiveQuantity
from app.core.schemas import Input, Output


class ClassInput(Input):
    name: str = Field(min_length=1, max_length=100)
    needs_prescription: bool = False
    needs_pharmacist: bool = False
    in_register: bool = False


class ClassOutput(Output):
    id: uuid.UUID
    name: str
    needs_prescription: bool
    needs_pharmacist: bool
    in_register: bool


class Restriction(Output):
    """What a till must ask for before it sells this item."""

    variant_id: uuid.UUID
    class_name: str
    needs_prescription: bool
    needs_pharmacist: bool


class MedicineInput(Input):
    class_id: uuid.UUID
    generic_name: str = Field(min_length=1, max_length=200)
    strength: str | None = Field(default=None, max_length=100)
    dosage_form: str | None = Field(default=None, max_length=100)
    manufacturer: str | None = Field(default=None, max_length=200)
    registration_number: str | None = Field(default=None, max_length=100)


class MedicineOutput(Output):
    class_id: uuid.UUID
    generic_name: str
    strength: str | None
    dosage_form: str | None
    manufacturer: str | None
    registration_number: str | None


class MedicineRow(Output):
    id: uuid.UUID  # the product
    name: str
    brand: str | None
    track_batches: bool
    # Empty until someone fills in the details.
    medicine: MedicineOutput | None


class PrescriptionLineInput(Input):
    variant_id: uuid.UUID
    quantity: PositiveQuantity
    directions: str | None = Field(default=None, max_length=500)


class PrescriptionInput(Input):
    branch_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    patient_name: str = Field(min_length=1, max_length=200)
    patient_phone: str | None = Field(default=None, max_length=50)
    prescriber_name: str = Field(min_length=1, max_length=200)
    prescriber_registration: str | None = Field(default=None, max_length=100)
    issued_on: date
    valid_until: date | None = None
    note: str | None = Field(default=None, max_length=1000)
    lines: list[PrescriptionLineInput] = Field(min_length=1, max_length=50)


class PrescriptionLineOutput(Output):
    id: uuid.UUID
    variant_id: uuid.UUID
    label: str
    unit: str
    quantity: Decimal
    dispensed: Decimal
    directions: str | None


class PrescriptionOutput(Output):
    id: uuid.UUID
    number: str
    branch_id: uuid.UUID
    customer_id: uuid.UUID | None
    patient_name: str
    patient_phone: str | None
    prescriber_name: str
    prescriber_registration: str | None
    issued_on: date
    valid_until: date | None
    note: str | None
    status: str
    created_at: datetime
    lines: list[PrescriptionLineOutput]


class RegisterRow(Output):
    id: uuid.UUID
    occurred_at: datetime
    label: str
    unit: str
    quantity: Decimal
    batch_numbers: str | None
    class_name: str
    sale_number: str
    prescription_number: str | None
    patient_name: str | None
    prescriber_name: str | None
    pharmacist: str | None
    missing: str | None


class BatchChoice(Output):
    id: uuid.UUID
    variant_id: uuid.UUID
    label: str
    number: str
    expiry_date: date | None
    status: str


class RecallInput(Input):
    reason: str = Field(min_length=3, max_length=2000)
    reference: str | None = Field(default=None, max_length=200)
    batch_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class RecallClose(Input):
    outcome: str = Field(min_length=3, max_length=2000)
    # Only if the recall was a mistake: puts the batches back on sale.
    release: bool = False


class RecallSummary(Output):
    id: uuid.UUID
    number: str
    reason: str
    reference: str | None
    status: str
    outcome: str | None
    created_at: datetime
    closed_at: datetime | None
    batches: list[BatchChoice]


class RecallStock(Output):
    branch_name: str
    label: str
    batch_number: str
    quantity: Decimal
    unit: str


class RecallSale(Output):
    """Someone who may still have the medicine."""

    sale_number: str
    occurred_at: datetime
    label: str
    batch_number: str
    quantity: Decimal
    customer_name: str | None
    customer_phone: str | None


class RecallSupply(Output):
    supplier_name: str
    receipt_number: str
    received_at: datetime
    label: str
    batch_number: str
    quantity: Decimal


class RecallDetails(RecallSummary):
    in_stock: list[RecallStock]
    sold: list[RecallSale]
    supplied: list[RecallSupply]
