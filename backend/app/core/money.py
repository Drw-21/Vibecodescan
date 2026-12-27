"""Exact money arithmetic. Floating point is never used for amounts."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, Field

ZERO = Decimal("0")
# Currencies whose smallest everyday unit is not 1/100. Everything else uses two decimals.
CURRENCY_DECIMALS = {"UGX": 0, "RWF": 0, "BIF": 0, "XAF": 0, "XOF": 0, "JPY": 0, "KRW": 0}


def currency_decimals(currency: str) -> int:
    return CURRENCY_DECIMALS.get(currency, 2)


def round_money(amount: Decimal, currency: str) -> Decimal:
    step = Decimal(1).scaleb(-currency_decimals(currency))
    return amount.quantize(step, rounding=ROUND_HALF_UP)


def _reject_floating_point(value: Any) -> Any:
    if isinstance(value, float):
        raise ValueError('Send amounts as text, for example "1500.00"')
    return value


def _finite(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise ValueError("Enter a valid number")
    return value


Money = Annotated[
    Decimal,
    BeforeValidator(_reject_floating_point),
    AfterValidator(_finite),
    Field(max_digits=19, decimal_places=4),
]
NonNegativeMoney = Annotated[Money, Field(ge=0)]
PositiveMoney = Annotated[Money, Field(gt=0)]
Quantity = Annotated[
    Decimal,
    BeforeValidator(_reject_floating_point),
    AfterValidator(_finite),
    Field(max_digits=18, decimal_places=3),
]
PositiveQuantity = Annotated[Quantity, Field(gt=0)]
NonNegativeQuantity = Annotated[Quantity, Field(ge=0)]
