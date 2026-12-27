import uuid

from fastapi import APIRouter

from app.api.dependencies import AnyMember, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.modules.taxes import service
from app.modules.taxes.service import RateInput, TaxCodeCreate, TaxCodeOutput, TaxCodeUpdate

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Tax"])
MANAGE = Permission.ORGANIZATION_MANAGE


def _one(ctx: Context, code_id: uuid.UUID) -> TaxCodeOutput:
    return next(code for code in service.list_codes(ctx) if code.id == code_id)


@router.get("/tax-codes")
def list_tax_codes(ctx: AnyMember) -> list[TaxCodeOutput]:
    return service.list_codes(ctx)


@router.post("/tax-codes", status_code=201)
def create_tax_code(data: TaxCodeCreate, ctx: Context = allowed(MANAGE)) -> TaxCodeOutput:
    return _one(ctx, service.create_code(ctx, data).id)


@router.patch("/tax-codes/{tax_code_id}")
def update_tax_code(
    tax_code_id: uuid.UUID, data: TaxCodeUpdate, ctx: Context = allowed(MANAGE)
) -> TaxCodeOutput:
    return _one(ctx, service.update_code(ctx, tax_code_id, data).id)


@router.post("/tax-codes/{tax_code_id}/rates", status_code=201)
def add_tax_rate(
    tax_code_id: uuid.UUID, data: RateInput, ctx: Context = allowed(MANAGE)
) -> TaxCodeOutput:
    return _one(ctx, service.add_rate(ctx, tax_code_id, data).id)
