"""Pure price arithmetic. ``frontend/lib/pricing.ts`` does the same, and both are tested against
``shared/pricing-cases.json``, so a till that is offline shows the same total as the server."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.core.money import ZERO, round_money
from app.modules.taxes.service import split_tax


@dataclass(frozen=True)
class PriceLine:
    quantity: Decimal
    unit_price: Decimal
    discount: Decimal
    tax_rate: Decimal


@dataclass(frozen=True)
class Priced:
    amount: Decimal
    discount: Decimal
    net: Decimal
    tax: Decimal

    @property
    def total(self) -> Decimal:
        return self.net + self.tax


def price_sale(
    lines: Sequence[PriceLine], sale_discount: Decimal, *, tax_inclusive: bool, currency: str
) -> list[Priced]:
    """Price each line. A discount on the whole sale is shared between lines by value."""
    amounts = [round_money(line.quantity * line.unit_price, currency) for line in lines]
    after_own = [amount - line.discount for amount, line in zip(amounts, lines, strict=True)]
    whole = sum(after_own, ZERO)
    priced: list[Priced] = []
    running = shared_so_far = ZERO
    for line, amount, remaining in zip(lines, amounts, after_own, strict=True):
        running += remaining
        shared = round_money(sale_discount * running / whole, currency) if whole else ZERO
        share = shared - shared_so_far
        shared_so_far = shared
        taxed = split_tax(
            remaining - share, line.tax_rate, inclusive=tax_inclusive, currency=currency
        )
        priced.append(Priced(amount, line.discount + share, taxed.net, taxed.tax))
    return priced
