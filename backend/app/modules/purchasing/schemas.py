import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import EmailStr, Field, model_validator

from app.core.money import NonNegativeMoney, PositiveMoney, PositiveQuantity
from app.core.schemas import Input, Output
from app.modules.payments.service import MoneyMethod


class SupplierCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    tax_number: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=1000)
    payment_days: int = Field(default=0, ge=0, le=365)
    lead_days: int | None = Field(default=None, ge=0, le=365)


class SupplierUpdate(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    tax_number: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=1000)
    payment_days: int | None = Field(default=None, ge=0, le=365)
    lead_days: int | None = Field(default=None, ge=0, le=365)
    is_active: bool | None = None


class SupplierOutput(Output):
    id: uuid.UUID
    name: str
    contact_name: str | None
    phone: str | None
    email: str | None
    tax_number: str | None
    address: str | None
    note: str | None
    payment_days: int
    lead_days: int | None
    is_active: bool
    # What the business owes them. Negative means it paid in advance.
    balance: Decimal
    # Average days from order to first delivery, and how many orders that is based on.
    measured_lead_days: Decimal | None
    measured_orders: int


class OrderLineInput(Input):
    pack_id: uuid.UUID
    quantity: PositiveQuantity
    unit_cost: NonNegativeMoney


class OrderInput(Input):
    supplier_id: uuid.UUID
    branch_id: uuid.UUID
    expected_on: date | None = None
    note: str | None = Field(default=None, max_length=500)
    lines: list[OrderLineInput] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def no_repeats(self) -> "OrderInput":
        if len({line.pack_id for line in self.lines}) != len(self.lines):
            raise ValueError("List each item once")
        return self


class OrderLineOutput(Output):
    id: uuid.UUID
    pack_id: uuid.UUID
    variant_id: uuid.UUID
    label: str
    quantity: Decimal
    units: Decimal
    unit_cost: Decimal | None
    received: Decimal
    track_batches: bool


class OrderOutput(Output):
    id: uuid.UUID
    number: str
    supplier_id: uuid.UUID
    supplier_name: str
    branch_id: uuid.UUID
    status: str
    created_at: datetime
    ordered_at: datetime | None
    expected_on: date | None
    note: str | None
    total: Decimal | None
    lines: list[OrderLineOutput]


class ReceiptLineInput(Input):
    pack_id: uuid.UUID
    order_line_id: uuid.UUID | None = None
    quantity: PositiveQuantity
    # Per pack. Left out, the ordered cost is used.
    unit_cost: NonNegativeMoney | None = None
    batch_number: str | None = Field(default=None, max_length=60)
    expiry_date: date | None = None


class ReceiptInput(Input):
    supplier_id: uuid.UUID
    branch_id: uuid.UUID
    order_id: uuid.UUID | None = None
    delivery_note: str | None = Field(default=None, max_length=100)
    lines: list[ReceiptLineInput] = Field(min_length=1, max_length=500)


class ReceiptLineOutput(Output):
    id: uuid.UUID
    pack_id: uuid.UUID
    variant_id: uuid.UUID
    batch_id: uuid.UUID | None
    label: str
    quantity: Decimal
    units: Decimal
    unit_cost: Decimal | None


class ReceiptOutput(Output):
    id: uuid.UUID
    number: str
    supplier_id: uuid.UUID
    supplier_name: str
    branch_id: uuid.UUID
    order_id: uuid.UUID | None
    invoice_id: uuid.UUID | None
    delivery_note: str | None
    received_at: datetime
    value: Decimal | None
    lines: list[ReceiptLineOutput]


class InvoiceInput(Input):
    supplier_id: uuid.UUID
    receipt_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    reference: str = Field(min_length=1, max_length=100)
    invoice_date: date
    # Left out, the supplier's usual terms are used.
    due_date: date | None = None
    net: NonNegativeMoney
    tax: NonNegativeMoney = Decimal("0")


class InvoiceOutput(Output):
    id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str
    branch_id: uuid.UUID
    reference: str
    invoice_date: date
    due_date: date
    net: Decimal
    tax: Decimal
    total: Decimal
    goods_value: Decimal
    # Payments settle the oldest invoices first.
    outstanding: Decimal
    cancelled_at: datetime | None


class SupplierPaymentInput(Input):
    supplier_id: uuid.UUID
    branch_id: uuid.UUID
    amount: PositiveMoney
    method: MoneyMethod
    reference: str | None = Field(default=None, max_length=100)
    # Given when the cash comes out of an open till.
    shift_id: uuid.UUID | None = None


class SupplierPaymentOutput(Output):
    id: uuid.UUID
    number: str
    supplier_id: uuid.UUID
    branch_id: uuid.UUID
    method: str
    amount: Decimal
    reference: str | None
    paid_at: datetime
    cancelled_at: datetime | None


class CancelInput(Input):
    reason: str = Field(min_length=3, max_length=500)


class PurchaseReturnInput(Input):
    supplier_id: uuid.UUID
    branch_id: uuid.UUID
    variant_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    # In the smallest unit.
    quantity: PositiveQuantity
    # What the supplier takes off the bill, without tax.
    credit: NonNegativeMoney
    tax: NonNegativeMoney = Decimal("0")
    reason: str = Field(min_length=3, max_length=500)


class PurchaseReturnOutput(Output):
    id: uuid.UUID
    number: str
    supplier_id: uuid.UUID
    branch_id: uuid.UUID
    variant_id: uuid.UUID
    quantity: Decimal
    credit: Decimal
    tax: Decimal
    reason: str
    created_at: datetime


class SupplierPrice(Output):
    """What one of the smallest unit cost on one delivery."""

    id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_name: str
    received_at: datetime
    pack_cost: Decimal
    units: Decimal
    unit_cost: Decimal


OrderStatus = Literal["draft", "ordered", "part_received", "received", "cancelled"]
