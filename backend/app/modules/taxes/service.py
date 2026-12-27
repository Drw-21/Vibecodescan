import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.money import ZERO, round_money
from app.core.schemas import Input, Output
from app.modules.audit.service import record
from app.modules.organizations.models import Organization
from app.modules.taxes.models import TaxCode, TaxRate


class RateInput(Input):
    rate: Decimal = Field(ge=0, le=1, max_digits=9, decimal_places=6)
    valid_from: date


class TaxCodeCreate(Input):
    name: str = Field(min_length=1, max_length=100)
    kind: Literal["taxable", "zero_rated", "exempt"]
    rate: RateInput | None = None

    @model_validator(mode="after")
    def rate_matches_kind(self) -> "TaxCodeCreate":
        if (self.kind == "taxable") != (self.rate is not None):
            raise ValueError("Give a rate for taxable items only")
        return self


class TaxCodeUpdate(Input):
    is_default: Literal[True] | None = None
    is_active: bool | None = None


class RateOutput(Output):
    rate: Decimal
    valid_from: date


class TaxCodeOutput(Output):
    id: uuid.UUID
    name: str
    kind: str
    is_default: bool
    is_active: bool
    current_rate: Decimal
    rates: list[RateOutput]


def seed_tax_codes(db: Session, organization: Organization, _user_id: uuid.UUID) -> None:
    """New businesses start without tax. The owner adds rates confirmed by their accountant."""
    db.add(TaxCode(organization_id=organization.id, name="No tax", kind="exempt", is_default=True))
    db.flush()


def _codes(ctx: Context) -> dict[uuid.UUID, TaxCode]:
    query = select(TaxCode).where(TaxCode.organization_id == ctx.organization_id)
    return {code.id: code for code in ctx.db.scalars(query.order_by(TaxCode.name))}


def list_codes(ctx: Context) -> list[TaxCodeOutput]:
    codes = _codes(ctx)
    current = rates_on(ctx, codes, datetime.now(ctx.timezone).date())
    rates: dict[uuid.UUID, list[RateOutput]] = {code_id: [] for code_id in codes}
    query = select(TaxRate).where(TaxRate.organization_id == ctx.organization_id)
    for rate in ctx.db.scalars(query.order_by(TaxRate.valid_from.desc())):
        rates[rate.tax_code_id].append(RateOutput.model_validate(rate))
    return [
        TaxCodeOutput(
            id=code.id,
            name=code.name,
            kind=code.kind,
            is_default=code.is_default,
            is_active=code.is_active,
            current_rate=current[code.id],
            rates=rates[code.id],
        )
        for code in codes.values()
    ]


def rates_on(ctx: Context, code_ids: Iterable[uuid.UUID], day: date) -> dict[uuid.UUID, Decimal]:
    """The rate of each code on a day. Codes that are not taxed have a rate of zero."""
    wanted = set(code_ids)
    rows = ctx.db.execute(
        select(TaxRate.tax_code_id, TaxRate.rate)
        .where(
            TaxRate.organization_id == ctx.organization_id,
            TaxRate.tax_code_id.in_(wanted),
            TaxRate.valid_from <= day,
        )
        .order_by(TaxRate.tax_code_id, TaxRate.valid_from.desc())
        .ext(distinct_on(TaxRate.tax_code_id))
    )
    found = dict(list(rows))
    return {code_id: found.get(code_id, ZERO) for code_id in wanted}


def get_code(ctx: Context, code_id: uuid.UUID) -> TaxCode:
    code = _codes(ctx).get(code_id)
    if code is None:
        raise NotFound("Tax type not found.")
    return code


def default_code(ctx: Context) -> TaxCode:
    return next(code for code in _codes(ctx).values() if code.is_default)


def create_code(ctx: Context, data: TaxCodeCreate) -> TaxCode:
    if any(code.name.lower() == data.name.lower() for code in _codes(ctx).values()):
        raise Conflict("This tax type already exists.", code="name_taken")
    code = TaxCode(organization_id=ctx.organization_id, name=data.name, kind=data.kind)
    ctx.db.add(code)
    ctx.db.flush()
    if data.rate:
        ctx.db.add(
            TaxRate(
                organization_id=ctx.organization_id, tax_code_id=code.id, **data.rate.model_dump()
            )
        )
        ctx.db.flush()
    record(ctx, "tax_code.created", "tax_code", code.id, **data.model_dump())
    return code


def update_code(ctx: Context, code_id: uuid.UUID, data: TaxCodeUpdate) -> TaxCode:
    code = get_code(ctx, code_id)
    if data.is_active is False and (code.is_default or data.is_default):
        raise RuleViolation("Choose another default tax type first.")
    if data.is_default:
        ctx.db.execute(
            update(TaxCode)
            .where(TaxCode.organization_id == ctx.organization_id)
            .values(is_default=False)
        )
        code.is_default = True
        code.is_active = True
    elif data.is_active is not None:
        code.is_active = data.is_active
    record(ctx, "tax_code.updated", "tax_code", code.id, **data.model_dump(exclude_unset=True))
    ctx.db.flush()
    return code


def add_rate(ctx: Context, code_id: uuid.UUID, data: RateInput) -> TaxCode:
    """A new rate from today or later. Past days keep the rate they were sold at."""
    code = get_code(ctx, code_id)
    if code.kind != "taxable":
        raise RuleViolation("Only taxable types have a rate.")
    if data.valid_from < datetime.now(ctx.timezone).date():
        raise RuleViolation("A new rate must start today or later.")
    exists = ctx.db.scalar(
        select(TaxRate).where(
            TaxRate.organization_id == ctx.organization_id,
            TaxRate.tax_code_id == code_id,
            TaxRate.valid_from == data.valid_from,
        )
    )
    if exists:
        exists.rate = data.rate
    else:
        ctx.db.add(
            TaxRate(organization_id=ctx.organization_id, tax_code_id=code_id, **data.model_dump())
        )
    ctx.db.flush()
    record(ctx, "tax_rate.added", "tax_code", code.id, **data.model_dump())
    return code


@dataclass(frozen=True)
class Taxed:
    net: Decimal
    tax: Decimal

    @property
    def gross(self) -> Decimal:
        return self.net + self.tax


def split_tax(amount: Decimal, rate: Decimal, *, inclusive: bool, currency: str) -> Taxed:
    """Divide an amount into net and tax. Net plus tax always equals the total exactly."""
    if inclusive:
        tax = round_money(amount * rate / (1 + rate), currency)
        return Taxed(amount - tax, tax)
    return Taxed(amount, round_money(amount * rate, currency))
