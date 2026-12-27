import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field

from app.core.money import NonNegativeMoney, PositiveMoney
from app.core.schemas import Input, Output
from app.modules.sales.schemas import SaleLineInput, TillItem

Rate = Annotated[Decimal, Field(ge=0, le=1, max_digits=7, decimal_places=6)]


class OfflineLine(SaleLineInput):
    # The tax rate the till used.
    tax_rate: Rate


class OfflinePayment(Input):
    # Credit and points need the server's figures, so they cannot be used offline.
    method: Literal["cash", "mtn_momo", "airtel_money", "card", "bank"]
    amount: PositiveMoney
    reference: str | None = Field(default=None, max_length=100)


class OfflineSaleInput(Input):
    """A sale that already happened. The Idempotency-Key is the key the till made for it."""

    number: str = Field(max_length=40, pattern=r"^[A-Z0-9-]+-OFF-\d{6}-\d{6}-[A-Z0-9]{4}$")
    shift_id: uuid.UUID
    # Who made the sale.
    sold_by: uuid.UUID
    customer_id: uuid.UUID | None = None
    occurred_at: AwareDatetime
    # The till's clock now. A wrong clock is corrected by the difference with the server's.
    sent_at: AwareDatetime
    tax_inclusive: bool
    lines: list[OfflineLine] = Field(min_length=1, max_length=200)
    discount: NonNegativeMoney = Decimal("0")
    payments: list[OfflinePayment] = Field(max_length=5)
    note: str | None = Field(default=None, max_length=500)


class OfflineSaleResult(Output):
    sale_id: uuid.UUID
    # Different from the number sent if the sale had been saved before the connection was lost.
    number: str
    issues: int


class OfflineItem(TillItem):
    is_active: bool
    # Needs a prescription or a pharmacist, so it cannot be sold offline.
    is_restricted: bool


class OfflineItems(Output):
    items: list[OfflineItem]
    next_cursor: uuid.UUID | None
    # Send this as ``since`` next time to get only what changed.
    as_of: datetime


class IssueOutput(Output):
    id: uuid.UUID
    branch_id: uuid.UUID
    sale_id: uuid.UUID
    sale_number: str
    sold_at: datetime
    kind: str
    details: dict[str, Any]
    status: str
    note: str | None
    settled_at: datetime | None


class IssueSettle(Input):
    note: str = Field(min_length=3, max_length=500)
    # For missing stock of an item with batches: the batch the goods came from.
    batch_id: uuid.UUID | None = None
