import uuid
from decimal import Decimal
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import AfterValidator, Field

from app.core.money import NonNegativeMoney
from app.core.schemas import Input, Output


def _known_timezone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("Unknown time zone")
    return value


Timezone = Annotated[str, AfterValidator(_known_timezone)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Country = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
ShortCode = Annotated[str, Field(pattern=r"^[A-Z0-9]{2,8}$")]
OptionalText = Annotated[str | None, Field(max_length=500)]


class OrganizationCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    industry: str = Field(default="general_retail", max_length=50)
    country: Country = "UG"
    currency: Currency = "UGX"
    timezone: Timezone = "Africa/Kampala"
    pharmacy_enabled: bool = False
    branch_name: str = Field(default="Main branch", min_length=1, max_length=200)
    branch_code: ShortCode = "MAIN"


class OrganizationUpdate(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    legal_name: str | None = Field(default=None, max_length=200)
    tax_number: str | None = Field(default=None, max_length=50)
    industry: str | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, max_length=50)
    address: OptionalText = None
    country: Country | None = None
    timezone: Timezone | None = None
    locale: str | None = Field(default=None, max_length=20)
    fiscal_year_start_month: int | None = Field(default=None, ge=1, le=12)
    tax_registered: bool | None = None
    prices_include_tax: bool | None = None
    receipt_footer: OptionalText = None
    cashier_discount_limit: Decimal | None = Field(default=None, ge=0, le=1)
    offline_limit_hours: int | None = Field(default=None, ge=1, le=168)
    pharmacy_enabled: bool | None = None
    attendance_enabled: bool | None = None
    analyst_enabled: bool | None = None
    loyalty_spend_per_point: NonNegativeMoney | None = None
    loyalty_point_value: NonNegativeMoney | None = None


class OrganizationOutput(Output):
    id: uuid.UUID
    name: str
    legal_name: str | None
    tax_number: str | None
    industry: str
    phone: str | None
    address: str | None
    country: str
    currency: str
    timezone: str
    locale: str
    fiscal_year_start_month: int
    tax_registered: bool
    prices_include_tax: bool
    receipt_footer: str | None
    cashier_discount_limit: Decimal
    offline_limit_hours: int
    pharmacy_enabled: bool
    attendance_enabled: bool
    analyst_enabled: bool
    loyalty_spend_per_point: Decimal
    loyalty_point_value: Decimal


class BranchCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    code: ShortCode
    phone: str | None = Field(default=None, max_length=50)
    address: OptionalText = None


class BranchUpdate(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    address: OptionalText = None
    is_active: bool | None = None


class BranchOutput(Output):
    id: uuid.UUID
    name: str
    code: str
    phone: str | None
    address: str | None
    is_active: bool


class DeviceCreate(Input):
    branch_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)
    code: ShortCode


class DeviceUpdate(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class DeviceOutput(Output):
    id: uuid.UUID
    branch_id: uuid.UUID
    name: str
    code: str
    is_active: bool
