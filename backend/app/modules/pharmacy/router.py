import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page, Reason
from app.modules.pharmacy import service
from app.modules.pharmacy.schemas import (
    BatchChoice,
    ClassInput,
    ClassOutput,
    MedicineInput,
    MedicineOutput,
    MedicineRow,
    PrescriptionInput,
    PrescriptionOutput,
    RecallClose,
    RecallDetails,
    RecallInput,
    RecallSummary,
    RegisterRow,
    Restriction,
)
from app.modules.platform.service import run_once

router = APIRouter(prefix="/organizations/{organization_id}/pharmacy", tags=["Pharmacy"])
VIEW = Permission.PHARMACY_VIEW
MANAGE = Permission.PHARMACY_MANAGE
Limit = Annotated[int, Query(ge=1, le=200)]


@router.get("/classes")
def list_classes(ctx: Context = allowed(Permission.PRODUCTS_VIEW)) -> list[ClassOutput]:
    return [ClassOutput.model_validate(item) for item in service.list_classes(ctx)]


@router.post("/classes", status_code=201)
def create_class(data: ClassInput, ctx: Context = allowed(MANAGE)) -> ClassOutput:
    return ClassOutput.model_validate(service.save_class(ctx, data))


@router.put("/classes/{class_id}")
def update_class(
    class_id: uuid.UUID, data: ClassInput, ctx: Context = allowed(MANAGE)
) -> ClassOutput:
    return ClassOutput.model_validate(service.save_class(ctx, data, class_id))


@router.get("/restrictions")
def list_restrictions(ctx: Context = allowed(Permission.SALES_CREATE)) -> list[Restriction]:
    """Items a till may sell only with a prescription or a pharmacist."""
    return service.list_restrictions(ctx)


@router.get("/medicines")
def list_medicines(
    ctx: Context = allowed(Permission.PRODUCTS_VIEW),
    search: Annotated[str | None, Query(max_length=100)] = None,
    missing_only: bool = False,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[MedicineRow]:
    rows = service.list_medicines(
        ctx, search=search, missing_only=missing_only, cursor=cursor, limit=limit + 1
    )
    return Page.of(rows, limit)


@router.put("/medicines/{product_id}")
def save_medicine(
    product_id: uuid.UUID, data: MedicineInput, ctx: Context = allowed(MANAGE)
) -> MedicineOutput:
    return MedicineOutput.model_validate(service.save_medicine(ctx, product_id, data))


@router.get("/prescriptions")
def list_prescriptions(
    branch_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    search: Annotated[str | None, Query(max_length=100)] = None,
    status: Literal["open", "completed", "cancelled"] | None = None,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[PrescriptionOutput]:
    rows = service.list_prescriptions(
        ctx, branch_id, search=search, status=status, cursor=cursor, limit=limit + 1
    )
    return Page.of(rows, limit)


@router.post("/prescriptions", status_code=201)
def create_prescription(
    data: PrescriptionInput, key: IdempotencyKey = None, ctx: Context = allowed(VIEW)
) -> PrescriptionOutput:
    return run_once(
        ctx,
        "prescription",
        key,
        data,
        PrescriptionOutput,
        lambda: service.create_prescription(ctx, data),
    )


@router.get("/prescriptions/{prescription_id}")
def read_prescription(
    prescription_id: uuid.UUID, ctx: Context = allowed(VIEW)
) -> PrescriptionOutput:
    return service.get_prescription(ctx, prescription_id)


@router.post("/prescriptions/{prescription_id}/cancel")
def cancel_prescription(
    prescription_id: uuid.UUID, data: Reason, ctx: Context = allowed(VIEW)
) -> PrescriptionOutput:
    return service.cancel_prescription(ctx, prescription_id, data.reason)


@router.get("/register")
def list_register(
    branch_id: uuid.UUID,
    since: date,
    until: date,
    ctx: Context = allowed(VIEW),
    everything: bool = False,
) -> list[RegisterRow]:
    """Controlled medicines sold, and any sale that missed a rule. Or every restricted sale."""
    return service.list_register(ctx, branch_id, since, until, everything=everything)


@router.get("/batches")
def search_batches(
    search: Annotated[str, Query(min_length=1, max_length=100)],
    ctx: Context = allowed(MANAGE),
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[BatchChoice]:
    return service.search_batches(ctx, search, limit)


@router.get("/recalls")
def list_recalls(ctx: Context = allowed(MANAGE)) -> list[RecallSummary]:
    return service.list_recalls(ctx)


@router.post("/recalls", status_code=201)
def open_recall(
    data: RecallInput, key: IdempotencyKey = None, ctx: Context = allowed(MANAGE)
) -> RecallDetails:
    return run_once(ctx, "recall", key, data, RecallDetails, lambda: service.open_recall(ctx, data))


@router.get("/recalls/{recall_id}")
def read_recall(recall_id: uuid.UUID, ctx: Context = allowed(MANAGE)) -> RecallDetails:
    return service.get_recall(ctx, recall_id)


@router.post("/recalls/{recall_id}/close")
def close_recall(
    recall_id: uuid.UUID, data: RecallClose, ctx: Context = allowed(MANAGE)
) -> RecallDetails:
    return service.close_recall(ctx, recall_id, data.outcome, release=data.release)
