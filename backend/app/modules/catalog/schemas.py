import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from app.core.money import NonNegativeMoney, NonNegativeQuantity, PositiveQuantity
from app.core.schemas import Input, Output


def _blank_is_none(value: str | None) -> str | None:
    return value or None


Code = Annotated[str | None, Field(max_length=60), AfterValidator(_blank_is_none)]


class CategoryInput(Input):
    name: str = Field(min_length=1, max_length=100)


class CategoryOutput(Output):
    id: uuid.UUID
    name: str


class PackCreate(Input):
    name: str = Field(min_length=1, max_length=50)
    units: PositiveQuantity = Decimal("1")
    price: NonNegativeMoney
    barcode: Code = None


class PackUpdate(Input):
    """The number of units cannot change, because past sales used it. Add another pack instead."""

    name: str | None = Field(default=None, min_length=1, max_length=50)
    price: NonNegativeMoney | None = None
    barcode: Code = None
    is_active: bool | None = None


class PackOutput(Output):
    id: uuid.UUID
    variant_id: uuid.UUID
    name: str
    units: Decimal
    price: Decimal
    barcode: str | None
    is_active: bool


class VariantCreate(Input):
    name: str | None = Field(default=None, max_length=100)
    sku: Code = None
    unit: str = Field(default="piece", min_length=1, max_length=30)
    reorder_level: NonNegativeQuantity = Decimal("0")
    reorder_quantity: NonNegativeQuantity = Decimal("0")
    packs: list[PackCreate] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def distinct_packs(self) -> "VariantCreate":
        if len({pack.name.lower() for pack in self.packs}) != len(self.packs):
            raise ValueError("Give each pack a different name")
        return self


class VariantUpdate(Input):
    name: str | None = Field(default=None, max_length=100)
    sku: Code = None
    unit: str | None = Field(default=None, min_length=1, max_length=30)
    reorder_level: NonNegativeQuantity | None = None
    reorder_quantity: NonNegativeQuantity | None = None
    is_active: bool | None = None


class VariantOutput(Output):
    id: uuid.UUID
    product_id: uuid.UUID
    name: str | None
    sku: str | None
    unit: str
    reorder_level: Decimal
    reorder_quantity: Decimal
    is_active: bool
    packs: list[PackOutput]


class ProductCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    brand: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    kind: Literal["goods", "service"] = "goods"
    category_id: uuid.UUID | None = None
    tax_code_id: uuid.UUID | None = None
    track_batches: bool = False
    variants: list[VariantCreate] = Field(min_length=1, max_length=50)


class ProductUpdate(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    brand: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    category_id: uuid.UUID | None = None
    tax_code_id: uuid.UUID | None = None
    track_batches: bool | None = None
    is_active: bool | None = None


class ProductOutput(Output):
    id: uuid.UUID
    name: str
    brand: str | None
    description: str | None
    kind: str
    category_id: uuid.UUID | None
    tax_code_id: uuid.UUID
    track_batches: bool
    is_active: bool
    updated_at: datetime
    variants: list[VariantOutput]


class PriceChangeOutput(Output):
    created_at: datetime
    old_price: Decimal | None
    new_price: Decimal
    changed_by: uuid.UUID | None


class PackOption(Output):
    """A pack to choose in an order or delivery."""

    id: uuid.UUID
    variant_id: uuid.UUID
    label: str
    unit: str
    units: Decimal
    track_batches: bool
