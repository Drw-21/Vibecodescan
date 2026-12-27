import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import Field, model_validator

from app.core.money import NonNegativeMoney, PositiveQuantity
from app.core.schemas import Input, Output
from app.modules.members.schemas import ManagerApproval
from app.modules.payments.service import PaymentInput, PaymentOutput


class SaleLineInput(Input):
    pack_id: uuid.UUID
    quantity: PositiveQuantity
    # The price the till showed. It must still be the current price.
    unit_price: NonNegativeMoney
    discount: NonNegativeMoney = Decimal("0")


class SaleCreate(Input):
    shift_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    lines: list[SaleLineInput] = Field(min_length=1, max_length=200)
    # Taken off the whole sale, after discounts on single lines.
    discount: NonNegativeMoney = Decimal("0")
    # Cash is what the customer handed over; the server works out the change.
    payments: list[PaymentInput] = Field(max_length=6)
    note: str | None = Field(default=None, max_length=500)
    approval: ManagerApproval | None = None
    # Approvals and facts that industry add-ons need, such as a pharmacist and a prescription.
    approvals: dict[str, ManagerApproval] = Field(default_factory=dict, max_length=5)
    extras: dict[str, uuid.UUID | str] = Field(default_factory=dict, max_length=10)

    @model_validator(mode="after")
    def one_payment_per_method(self) -> "SaleCreate":
        methods = [payment.method for payment in self.payments]
        if len(set(methods)) != len(methods):
            raise ValueError("Use each payment method once")
        return self


class SaleLineOutput(Output):
    id: uuid.UUID
    pack_id: uuid.UUID
    variant_id: uuid.UUID
    label: str
    quantity: Decimal
    unit_price: Decimal
    discount: Decimal
    tax_rate: Decimal
    net: Decimal
    tax: Decimal
    total: Decimal
    returned: Decimal
    cost: Decimal | None


class SaleOutput(Output):
    id: uuid.UUID
    number: str
    branch_id: uuid.UUID
    shift_id: uuid.UUID
    customer_id: uuid.UUID | None
    customer_name: str | None
    occurred_at: datetime
    discount: Decimal
    net: Decimal
    tax: Decimal
    total: Decimal
    cost: Decimal | None
    tendered: Decimal
    change: Decimal
    returned_total: Decimal
    points_earned: int
    note: str | None
    created_by: uuid.UUID | None
    is_offline: bool
    lines: list[SaleLineOutput]
    payments: list[PaymentOutput]


class SaleSummary(Output):
    id: uuid.UUID
    number: str
    branch_id: uuid.UUID
    customer_name: str | None
    occurred_at: datetime
    total: Decimal
    returned_total: Decimal
    created_by: uuid.UUID | None
    is_offline: bool


class ReturnLineInput(Input):
    sale_line_id: uuid.UUID
    quantity: PositiveQuantity
    # Put back on the shelf. Medicines normally should not be.
    restock: bool = False


class ReturnCreate(Input):
    reason: str = Field(min_length=3, max_length=500)
    lines: list[ReturnLineInput] = Field(min_length=1, max_length=200)
    refunds: list[PaymentInput] = Field(max_length=6)
    shift_id: uuid.UUID | None = None
    approval: ManagerApproval | None = None

    @model_validator(mode="after")
    def no_repeats(self) -> "ReturnCreate":
        if len({line.sale_line_id for line in self.lines}) != len(self.lines):
            raise ValueError("List each item once")
        if len({refund.method for refund in self.refunds}) != len(self.refunds):
            raise ValueError("Use each refund method once")
        return self


class ReturnLineOutput(Output):
    sale_line_id: uuid.UUID
    quantity: Decimal
    total: Decimal
    restocked: bool


class ReturnOutput(Output):
    id: uuid.UUID
    number: str
    sale_id: uuid.UUID
    occurred_at: datetime
    reason: str
    net: Decimal
    tax: Decimal
    total: Decimal
    lines: list[ReturnLineOutput]
    payments: list[PaymentOutput]


class TillItem(Output):
    """One pack that can be sold, with what the till needs to price it."""

    id: uuid.UUID = Field(description="The pack")
    variant_id: uuid.UUID
    product_id: uuid.UUID
    label: str
    pack_name: str
    units: Decimal
    unit: str
    price: Decimal
    barcode: str | None
    sku: str | None
    tax_rate: Decimal
    is_service: bool
    # What can be sold, in the smallest unit.
    sellable: Decimal
