import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.core.money import NonNegativeMoney
from app.core.schemas import Input, Output

AccountType = Literal["asset", "liability", "equity", "income", "expense"]


class AccountCreate(Input):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    type: AccountType
    is_long_term: bool = False


class AccountUpdate(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class AccountOutput(Output):
    id: uuid.UUID
    code: str
    name: str
    type: AccountType
    system_key: str | None
    is_control: bool
    is_long_term: bool
    is_active: bool


class ManualLine(Input):
    account_id: uuid.UUID
    debit: NonNegativeMoney = Decimal("0")
    credit: NonNegativeMoney = Decimal("0")
    memo: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def one_side(self) -> "ManualLine":
        if (self.debit > 0) == (self.credit > 0):
            raise ValueError("Give each line either a debit or a credit")
        return self


class ManualEntry(Input):
    entry_date: date
    description: str = Field(min_length=1, max_length=500)
    branch_id: uuid.UUID | None = None
    lines: list[ManualLine] = Field(min_length=2, max_length=200)


class ReversalInput(Input):
    reason: str = Field(min_length=3, max_length=400)


class JournalLineOutput(Output):
    account_id: uuid.UUID
    debit: Decimal
    credit: Decimal
    memo: str | None


class JournalEntryOutput(Output):
    id: uuid.UUID
    entry_date: date
    occurred_at: datetime
    branch_id: uuid.UUID | None
    source_type: str
    source_id: uuid.UUID
    reference: str | None
    description: str
    created_by: uuid.UUID | None
    lines: list[JournalLineOutput]
    reversed: bool = False


class LockInput(Input):
    closed_through: date | None


class LockOutput(Output):
    closed_through: date | None


class StatementLine(Output):
    id: uuid.UUID
    entry_date: date
    occurred_at: datetime
    description: str
    reference: str | None
    # Positive adds to what is owed.
    amount: Decimal
