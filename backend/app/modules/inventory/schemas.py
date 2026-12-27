import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.core.money import (
    NonNegativeMoney,
    NonNegativeQuantity,
    PositiveQuantity,
)
from app.core.schemas import Input, Output

BatchNumber = Annotated[str | None, Field(max_length=60)]
# Kinds that add stock, and kinds that remove it.
ADDING_KINDS = {"opening", "found"}
AdjustmentKind = Literal["opening", "found", "damaged", "expired", "lost", "own_use"]


class AdjustmentLineInput(Input):
    variant_id: uuid.UUID
    quantity: PositiveQuantity
    # For stock coming in.
    batch_number: BatchNumber = None
    expiry_date: date | None = None
    unit_cost: NonNegativeMoney | None = None
    # For stock going out.
    batch_id: uuid.UUID | None = None


class AdjustmentCreate(Input):
    branch_id: uuid.UUID
    kind: AdjustmentKind
    reason: str | None = Field(default=None, max_length=500)
    lines: list[AdjustmentLineInput] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def reason_given(self) -> "AdjustmentCreate":
        if self.kind != "opening" and not self.reason:
            raise ValueError("Give a reason")
        return self


class CountLineInput(Input):
    variant_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    counted: NonNegativeQuantity


class CountCreate(Input):
    branch_id: uuid.UUID
    reason: str | None = Field(default=None, max_length=500)
    lines: list[CountLineInput] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def counted_once(self) -> "CountCreate":
        if len({(line.variant_id, line.batch_id) for line in self.lines}) != len(self.lines):
            raise ValueError("Each item can be counted only once")
        return self


class Decision(Input):
    approve: bool


class AdjustmentLineOutput(Output):
    variant_id: uuid.UUID
    batch_id: uuid.UUID | None
    quantity: Decimal
    counted: Decimal | None
    label: str
    batch_number: str | None


class AdjustmentOutput(Output):
    id: uuid.UUID
    branch_id: uuid.UUID
    number: str
    kind: str
    reason: str | None
    status: str
    requested_by: uuid.UUID | None
    created_at: datetime
    decided_at: datetime | None
    lines: list[AdjustmentLineOutput]


class TransferLineInput(Input):
    variant_id: uuid.UUID
    quantity: PositiveQuantity
    batch_id: uuid.UUID | None = None


class TransferCreate(Input):
    from_branch_id: uuid.UUID
    to_branch_id: uuid.UUID
    note: str | None = Field(default=None, max_length=500)
    lines: list[TransferLineInput] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def different_branches(self) -> "TransferCreate":
        if self.from_branch_id == self.to_branch_id:
            raise ValueError("Choose two different branches")
        return self


class ReceivedLine(Input):
    line_id: uuid.UUID
    received: NonNegativeQuantity


class TransferReceive(Input):
    """Lines that are left out arrived in full."""

    lines: list[ReceivedLine] = Field(default_factory=list, max_length=1000)


class TransferLineOutput(Output):
    id: uuid.UUID
    variant_id: uuid.UUID
    batch_id: uuid.UUID | None
    quantity: Decimal
    received: Decimal | None
    label: str
    batch_number: str | None


class TransferOutput(Output):
    id: uuid.UUID
    number: str
    from_branch_id: uuid.UUID
    to_branch_id: uuid.UUID
    status: str
    note: str | None
    created_at: datetime
    received_at: datetime | None
    lines: list[TransferLineOutput]


class StockOutput(Output):
    id: uuid.UUID = Field(description="The variant")
    product_id: uuid.UUID
    label: str
    sku: str | None
    unit: str
    track_batches: bool
    on_hand: Decimal
    # Not expired, recalled or set aside.
    sellable: Decimal
    reorder_level: Decimal
    is_low: bool
    # Hidden from people who may not see costs.
    average_cost: Decimal | None
    value: Decimal | None


class BatchOutput(Output):
    id: uuid.UUID | None
    variant_id: uuid.UUID
    label: str
    unit: str
    number: str | None
    expiry_date: date | None
    status: str
    quantity: Decimal
    is_expired: bool


class MovementOutput(Output):
    id: uuid.UUID
    occurred_at: datetime
    branch_id: uuid.UUID
    variant_id: uuid.UUID
    batch_id: uuid.UUID | None
    kind: str
    quantity: Decimal
    value: Decimal | None
    source_type: str
    source_id: uuid.UUID
    created_by: uuid.UUID | None


class ImportRow(Input):
    name: str = Field(min_length=1, max_length=200)
    variant: str | None = Field(default=None, max_length=100)
    category: str | None = Field(default=None, max_length=100)
    brand: str | None = Field(default=None, max_length=100)
    sku: str | None = Field(default=None, max_length=60)
    barcode: str | None = Field(default=None, max_length=60)
    unit: str = Field(default="piece", min_length=1, max_length=30)
    price: NonNegativeMoney
    reorder_level: NonNegativeQuantity = Decimal("0")
    opening_quantity: NonNegativeQuantity = Decimal("0")
    unit_cost: NonNegativeMoney | None = None
    batch_number: BatchNumber = None
    expiry_date: date | None = None

    @model_validator(mode="after")
    def cost_for_stock(self) -> "ImportRow":
        if self.opening_quantity > 0 and self.unit_cost is None:
            raise ValueError("Give the unit cost of the opening stock")
        return self


class ImportRequest(Input):
    branch_id: uuid.UUID
    rows: list[ImportRow] = Field(min_length=1, max_length=300)


class ImportResult(Output):
    products: int
    with_stock: int
