import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import EmailStr, Field

from app.core.money import NonNegativeMoney, PositiveMoney
from app.core.schemas import Input, Output
from app.modules.payments.service import MoneyMethod


class CustomerCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    tax_number: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=1000)
    credit_limit: NonNegativeMoney = Decimal("0")


class CustomerUpdate(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    tax_number: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=1000)
    credit_limit: NonNegativeMoney | None = None
    is_active: bool | None = None


class CustomerOutput(Output):
    id: uuid.UUID
    name: str
    phone: str | None
    email: str | None
    tax_number: str | None
    address: str | None
    note: str | None
    credit_limit: Decimal
    loyalty_points: int
    is_active: bool
    # What they owe. Negative means the business owes them.
    balance: Decimal


class CustomerPaymentInput(Input):
    amount: PositiveMoney
    method: MoneyMethod
    reference: str | None = Field(default=None, max_length=100)
    branch_id: uuid.UUID
    shift_id: uuid.UUID | None = None


class CustomerPaymentOutput(Output):
    id: uuid.UUID
    number: str
    amount: Decimal
    balance: Decimal


class StatementLine(Output):
    id: uuid.UUID
    entry_date: date
    occurred_at: datetime
    description: str
    reference: str | None
    # Positive adds to what they owe.
    amount: Decimal
