"""Rules for selling medicines. They come from settings, because laws differ and change.

Nothing here gives clinical advice. Prescriptions are stored as the prescriber wrote them.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import Context
from app.core.errors import Conflict, Forbidden, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.permissions import Permission
from app.modules.audit.service import record
from app.modules.catalog.repository import contains
from app.modules.catalog.service import get_items, set_keywords
from app.modules.customers.service import get_customer
from app.modules.inventory import ledger
from app.modules.inventory.models import Batch
from app.modules.inventory.service import set_batch_status
from app.modules.members.service import verify_approval
from app.modules.organizations.models import Organization
from app.modules.organizations.service import get_branch, get_organization
from app.modules.pharmacy import repository
from app.modules.pharmacy.models import (
    Dispensing,
    Medicine,
    MedicineClass,
    Prescription,
    PrescriptionLine,
    Recall,
    RecallBatch,
)
from app.modules.pharmacy.schemas import (
    BatchChoice,
    ClassInput,
    MedicineInput,
    MedicineOutput,
    MedicineRow,
    PrescriptionInput,
    PrescriptionLineOutput,
    PrescriptionOutput,
    RecallDetails,
    RecallInput,
    RecallSale,
    RecallStock,
    RecallSummary,
    RecallSupply,
    RegisterRow,
    Restriction,
)
from app.modules.platform.service import next_number
from app.modules.sales.models import Sale, SaleLine, SaleLineBatch, SaleReturn, SaleReturnLine
from app.modules.sales.service import Concern, SaleCheck

# Starting points only. Each business sets the rules its own regulator requires.
STARTING_CLASSES = [
    ClassInput(name="General sale"),
    ClassInput(name="Pharmacy medicine", needs_pharmacist=True),
    ClassInput(name="Prescription only", needs_prescription=True, needs_pharmacist=True),
    ClassInput(
        name="Controlled medicine", needs_prescription=True, needs_pharmacist=True, in_register=True
    ),
]
LIST_LIMIT = 1000


def seed_classes(db: Session, organization: Organization, _user_id: uuid.UUID) -> None:
    db.add_all(
        MedicineClass(organization_id=organization.id, **item.model_dump())
        for item in STARTING_CLASSES
    )
    db.flush()


def _require_enabled(ctx: Context) -> None:
    if not get_organization(ctx).pharmacy_enabled:
        raise RuleViolation("Pharmacy features are turned off.", code="pharmacy_off")


# ---- Classes and medicines ----


def list_classes(ctx: Context) -> list[MedicineClass]:
    return list(
        ctx.db.scalars(
            select(MedicineClass)
            .where(MedicineClass.organization_id == ctx.organization_id)
            .order_by(MedicineClass.id)
        )
    )


def _class(ctx: Context, class_id: uuid.UUID) -> MedicineClass:
    found = ctx.db.scalar(
        select(MedicineClass).where(
            MedicineClass.organization_id == ctx.organization_id, MedicineClass.id == class_id
        )
    )
    if found is None:
        raise NotFound("Class not found.")
    return found


def save_class(ctx: Context, data: ClassInput, class_id: uuid.UUID | None = None) -> MedicineClass:
    _require_enabled(ctx)
    if any(item.name == data.name and item.id != class_id for item in list_classes(ctx)):
        raise Conflict("Another class has this name.", code="name_taken")
    if class_id is None:
        item = MedicineClass(id=new_id(), organization_id=ctx.organization_id, **data.model_dump())
        ctx.db.add(item)
    else:
        item = _class(ctx, class_id)
        for name, value in data.model_dump().items():
            setattr(item, name, value)
    ctx.db.flush()
    record(ctx, "medicine_class.saved", "medicine_class", item.id, **data.model_dump())
    return item


def list_restrictions(ctx: Context) -> list[Restriction]:
    if not get_organization(ctx).pharmacy_enabled:
        return []
    return [
        Restriction(
            variant_id=variant_id,
            class_name=item.name,
            needs_prescription=item.needs_prescription,
            needs_pharmacist=item.needs_pharmacist,
        )
        for variant_id, item in repository.restricted(ctx.db, ctx.organization_id)
    ]


def list_medicines(ctx: Context, **filters: Any) -> list[MedicineRow]:
    _require_enabled(ctx)
    return [
        MedicineRow(
            id=product.id,
            name=product.name,
            brand=product.brand,
            track_batches=product.track_batches,
            medicine=MedicineOutput.model_validate(medicine) if medicine else None,
        )
        for product, medicine in repository.medicines(ctx.db, ctx.organization_id, **filters)
    ]


def save_medicine(ctx: Context, product_id: uuid.UUID, data: MedicineInput) -> Medicine:
    _require_enabled(ctx)
    _class(ctx, data.class_id)
    # Lets people find a brand by typing its generic name, at the till and everywhere else.
    set_keywords(ctx, product_id, data.generic_name)
    medicine = ctx.db.scalar(
        select(Medicine).where(
            Medicine.organization_id == ctx.organization_id, Medicine.product_id == product_id
        )
    )
    if medicine is None:
        medicine = Medicine(
            id=new_id(),
            organization_id=ctx.organization_id,
            product_id=product_id,
            **data.model_dump(),
        )
        ctx.db.add(medicine)
    else:
        for name, value in data.model_dump().items():
            setattr(medicine, name, value)
    ctx.db.flush()
    record(ctx, "medicine.saved", "product", product_id, **data.model_dump())
    return medicine


# ---- Prescriptions ----


def _label(product_name: str, variant_name: str | None) -> str:
    return f"{product_name} {variant_name}" if variant_name else product_name


def create_prescription(ctx: Context, data: PrescriptionInput) -> PrescriptionOutput:
    _require_enabled(ctx)
    get_branch(ctx, data.branch_id)
    today = ledger.today(ctx)
    if data.issued_on > today:
        raise RuleViolation("The prescription date is in the future.")
    if data.valid_until and data.valid_until < data.issued_on:
        raise RuleViolation("The last valid day is before the prescription date.")
    if data.customer_id:
        get_customer(ctx, data.customer_id)
    if len({line.variant_id for line in data.lines}) != len(data.lines):
        raise RuleViolation("Each medicine can be in a prescription only once.")
    items = get_items(ctx, [line.variant_id for line in data.lines])
    prescription = Prescription(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "prescription", "RX"),
        created_by=ctx.user_id,
        **data.model_dump(exclude={"lines"}),
    )
    ctx.db.add(prescription)
    ctx.db.flush()
    ctx.db.add_all(
        PrescriptionLine(
            id=new_id(),
            organization_id=ctx.organization_id,
            prescription_id=prescription.id,
            label=_label(items[line.variant_id].product.name, items[line.variant_id].variant.name),
            unit=items[line.variant_id].variant.unit,
            **line.model_dump(),
        )
        for line in data.lines
    )
    ctx.db.flush()
    record(
        ctx,
        "prescription.recorded",
        "prescription",
        prescription.id,
        number=prescription.number,
    )
    return get_prescription(ctx, prescription.id)


def _lines(ctx: Context, prescription_ids: Sequence[uuid.UUID]) -> list[PrescriptionLine]:
    return list(
        ctx.db.scalars(
            select(PrescriptionLine)
            .where(
                PrescriptionLine.organization_id == ctx.organization_id,
                PrescriptionLine.prescription_id.in_(prescription_ids),
            )
            .order_by(PrescriptionLine.id)
            .execution_options(populate_existing=True)
        )
    )


def _describe(ctx: Context, rows: Sequence[Prescription]) -> list[PrescriptionOutput]:
    lines = defaultdict(list)
    for line in _lines(ctx, [row.id for row in rows]):
        lines[line.prescription_id].append(PrescriptionLineOutput.model_validate(line))
    return [
        PrescriptionOutput(
            **{
                name: getattr(row, name)
                for name in PrescriptionOutput.model_fields
                if name != "lines"
            },
            lines=lines[row.id],
        )
        for row in rows
    ]


def _prescription(ctx: Context, *, lock: bool = False, **match: Any) -> Prescription:
    query = select(Prescription).where(Prescription.organization_id == ctx.organization_id)
    query = query.filter_by(**match)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    found = ctx.db.scalar(query)
    if found is None:
        raise NotFound("Prescription not found.", code="prescription_not_found")
    return found


def get_prescription(ctx: Context, prescription_id: uuid.UUID) -> PrescriptionOutput:
    found = _prescription(ctx, id=prescription_id)
    ctx.require_branch(found.branch_id)
    return _describe(ctx, [found])[0]


def list_prescriptions(
    ctx: Context,
    branch_id: uuid.UUID,
    *,
    search: str | None,
    status: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[PrescriptionOutput]:
    ctx.require_branch(branch_id)
    query = select(Prescription).where(
        Prescription.organization_id == ctx.organization_id, Prescription.branch_id == branch_id
    )
    for word in (search or "").split():
        query = query.where(
            Prescription.patient_name.ilike(contains(word))
            | Prescription.number.ilike(contains(word))
        )
    if status:
        query = query.where(Prescription.status == status)
    if cursor:
        query = query.where(Prescription.id < cursor)
    return _describe(ctx, list(ctx.db.scalars(query.order_by(Prescription.id.desc()).limit(limit))))


def cancel_prescription(
    ctx: Context, prescription_id: uuid.UUID, reason: str
) -> PrescriptionOutput:
    found = _prescription(ctx, id=prescription_id, lock=True)
    ctx.require_branch(found.branch_id)
    if found.status != "open":
        raise Conflict("This prescription is no longer open.", code="not_open")
    found.status = "cancelled"
    ctx.db.flush()
    record(ctx, "prescription.cancelled", "prescription", found.id, reason=reason)
    return _describe(ctx, [found])[0]


# ---- Selling ----


def check_sale(ctx: Context, check: SaleCheck) -> None:
    """Refuse a sale of restricted medicine without what its class asks for.

    A sale made offline already happened. It is accepted, and what was missing is written down.
    """
    if not get_organization(ctx).pharmacy_enabled:
        return
    classes = dict(
        repository.restricted(
            ctx.db, ctx.organization_id, {item.variant.id for item in check.items}
        )
    )
    if not classes:
        return
    needed: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    labels = {}
    for line, item in zip(check.data.lines, check.items, strict=True):
        found = classes.get(item.variant.id)
        if found and found.needs_prescription:
            needed[item.variant.id] += line.quantity * item.pack.units
            labels[item.variant.id] = item.label
    prescription = None
    number = str(check.data.extras.get("prescription", "")).strip().upper()
    if number:
        try:
            prescription = _use_prescription(ctx, check, number, needed)
        except (RuleViolation, NotFound):
            if not check.is_offline:
                raise
    elif needed and not check.is_offline:
        names = ", ".join(labels.values())
        raise RuleViolation(f"A prescription is needed for {names}.", code="prescription_required")
    approved_by = None
    if any(item.needs_pharmacist for item in classes.values()):
        approved_by = _pharmacist(ctx, check)
    check.notes["pharmacy"] = (classes, prescription, approved_by)


def _pharmacist(ctx: Context, check: SaleCheck) -> uuid.UUID | None:
    if ctx.can(Permission.PHARMACY_APPROVE):
        return ctx.membership_id
    if check.is_offline:
        return None
    approval = check.data.approvals.get("pharmacist")
    if approval is None:
        raise Forbidden("A pharmacist must approve this sale.", code="pharmacist_approval_required")
    return verify_approval(ctx, approval, Permission.PHARMACY_APPROVE, check.branch_id)


def _use_prescription(
    ctx: Context, check: SaleCheck, number: str, needed: dict[uuid.UUID, Decimal]
) -> Prescription:
    prescription = _prescription(ctx, number=number, lock=True)
    day = check.occurred_at.astimezone(ctx.timezone).date()
    if prescription.status != "open":
        raise RuleViolation(
            f"Prescription {number} is {prescription.status}.", code="prescription_closed"
        )
    if prescription.valid_until and prescription.valid_until < day:
        raise RuleViolation(f"Prescription {number} has expired.", code="prescription_expired")
    lines = {line.variant_id: line for line in _lines(ctx, [prescription.id])}
    for variant_id, quantity in needed.items():
        line = lines.get(variant_id)
        if line is None:
            raise RuleViolation(
                f"Prescription {number} does not include every medicine that needs one.",
                code="not_prescribed",
            )
        if line.dispensed + quantity > line.quantity:
            left = f"{line.quantity - line.dispensed:f}".rstrip("0").rstrip(".") or "0"
            raise RuleViolation(
                f"Only {left} {line.unit} of {line.label} are left on prescription {number}.",
                code="prescription_used",
            )
    # Checked for every line first, so a refused offline prescription is not half used.
    for variant_id, quantity in needed.items():
        lines[variant_id].dispensed += quantity
    if all(line.dispensed == line.quantity for line in lines.values()):
        prescription.status = "completed"
    return prescription


def record_sale(ctx: Context, check: SaleCheck, sale: Sale) -> None:
    if "pharmacy" not in check.notes:
        return
    classes, prescription, approved_by = check.notes["pharmacy"]
    units = {item.variant.id: item.variant.unit for item in check.items}
    lines = [line for line in _sale_lines(ctx, sale.id) if line.variant_id in classes]
    batches = _batch_numbers(ctx, [line.id for line in lines])
    for line in lines:
        item = classes[line.variant_id]
        missing = [
            name
            for name, absent in (
                ("prescription", item.needs_prescription and prescription is None),
                ("pharmacist", item.needs_pharmacist and approved_by is None),
            )
            if absent
        ]
        if missing:
            check.concerns.append(Concern("restricted", {"item": line.label, "missing": missing}))
        ctx.db.add(
            Dispensing(
                organization_id=ctx.organization_id,
                branch_id=sale.branch_id,
                sale_id=sale.id,
                sale_line_id=line.id,
                class_id=item.id,
                prescription_id=(
                    prescription.id if prescription and item.needs_prescription else None
                ),
                label=line.label,
                unit=units[line.variant_id],
                quantity=line.units,
                batch_numbers=batches.get(line.id),
                in_register=item.in_register,
                approved_by=approved_by if item.needs_pharmacist else None,
                missing=", ".join(missing) or None,
                occurred_at=sale.occurred_at,
                created_by=ctx.user_id,
            )
        )
    ctx.db.flush()


def _sale_lines(ctx: Context, sale_id: uuid.UUID) -> list[SaleLine]:
    return list(
        ctx.db.scalars(
            select(SaleLine)
            .where(SaleLine.organization_id == ctx.organization_id, SaleLine.sale_id == sale_id)
            .order_by(SaleLine.id)
        )
    )


def _batch_numbers(ctx: Context, line_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = ctx.db.execute(
        select(SaleLineBatch.sale_line_id, Batch.number)
        .join(Batch, repository.same(SaleLineBatch, Batch, SaleLineBatch.batch_id))
        .where(
            SaleLineBatch.organization_id == ctx.organization_id,
            SaleLineBatch.sale_line_id.in_(line_ids),
        )
        .order_by(SaleLineBatch.id)
    )
    found: dict[uuid.UUID, list[str]] = defaultdict(list)
    for line_id, number in rows:
        found[line_id].append(number)
    return {line_id: ", ".join(numbers)[:500] for line_id, numbers in found.items()}


def record_return(
    ctx: Context, _sale: Sale, returned: SaleReturn, lines: Sequence[SaleReturnLine]
) -> None:
    """Write returned medicine in the register, and make the prescription usable again."""
    by_line = {
        row.sale_line_id: row
        for row in ctx.db.scalars(
            select(Dispensing).where(
                Dispensing.organization_id == ctx.organization_id,
                Dispensing.sale_line_id.in_([line.sale_line_id for line in lines]),
                Dispensing.quantity > 0,
            )
        )
    }
    if not by_line:
        return
    sold = {line.id: line for line in _sale_lines(ctx, returned.sale_id)}
    for line in lines:
        original = by_line.get(line.sale_line_id)
        if original is None:
            continue
        sale_line = sold[line.sale_line_id]
        quantity = line.quantity * sale_line.units / sale_line.quantity
        ctx.db.add(
            Dispensing(
                organization_id=ctx.organization_id,
                branch_id=returned.branch_id,
                sale_id=returned.sale_id,
                sale_line_id=line.sale_line_id,
                class_id=original.class_id,
                prescription_id=original.prescription_id,
                label=original.label,
                unit=original.unit,
                quantity=-quantity,
                batch_numbers=original.batch_numbers,
                in_register=original.in_register,
                approved_by=None,
                missing=None,
                occurred_at=returned.occurred_at,
                created_by=ctx.user_id,
            )
        )
        if original.prescription_id:
            prescription = _prescription(ctx, id=original.prescription_id, lock=True)
            for item in _lines(ctx, [prescription.id]):
                if item.variant_id == sale_line.variant_id:
                    item.dispensed = max(item.dispensed - quantity, Decimal(0))
            if prescription.status == "completed":
                prescription.status = "open"
            ctx.db.flush()
    ctx.db.flush()


def list_register(
    ctx: Context, branch_id: uuid.UUID, since: date, until: date, *, everything: bool
) -> list[RegisterRow]:
    ctx.require_branch(branch_id)
    rows = repository.register(
        ctx.db,
        ctx.organization_id,
        branch_id=branch_id,
        start=datetime.combine(since, time(0), ctx.timezone),
        end=datetime.combine(until + timedelta(days=1), time(0), ctx.timezone),
        everything=everything,
        limit=LIST_LIMIT + 1,
    )
    if len(rows) > LIST_LIMIT:
        raise RuleViolation("Too many rows. Choose a shorter period.", code="too_many_rows")
    return [
        RegisterRow(
            id=row.id,
            occurred_at=row.occurred_at,
            label=row.label,
            unit=row.unit,
            quantity=row.quantity,
            batch_numbers=row.batch_numbers,
            class_name=class_name,
            sale_number=sale_number,
            prescription_number=prescription.number if prescription else None,
            patient_name=prescription.patient_name if prescription else None,
            prescriber_name=prescription.prescriber_name if prescription else None,
            pharmacist=pharmacist,
            missing=row.missing,
        )
        for row, class_name, sale_number, prescription, pharmacist in rows
    ]


# ---- Recalls ----


def _choice(batch: Batch, variant: Any, product: Any) -> BatchChoice:
    return BatchChoice(
        id=batch.id,
        variant_id=variant.id,
        label=_label(product.name, variant.name),
        number=batch.number,
        expiry_date=batch.expiry_date,
        status=batch.status,
    )


def search_batches(ctx: Context, search: str, limit: int) -> list[BatchChoice]:
    _require_enabled(ctx)
    return [
        _choice(*row) for row in repository.batches_of(ctx.db, ctx.organization_id, search, limit)
    ]


def open_recall(ctx: Context, data: RecallInput) -> RecallDetails:
    """Stop selling these batches everywhere at once."""
    _require_enabled(ctx)
    batch_ids = sorted(set(data.batch_ids))
    set_batch_status(ctx, batch_ids, "recalled")
    recall = Recall(
        id=new_id(),
        organization_id=ctx.organization_id,
        number=next_number(ctx, "recall", "RCL"),
        reason=data.reason,
        reference=data.reference,
        status="open",
        created_by=ctx.user_id,
    )
    ctx.db.add(recall)
    ctx.db.flush()
    ctx.db.add_all(
        RecallBatch(organization_id=ctx.organization_id, recall_id=recall.id, batch_id=batch_id)
        for batch_id in batch_ids
    )
    ctx.db.flush()
    record(
        ctx,
        "recall.opened",
        "recall",
        recall.id,
        number=recall.number,
        batches=[str(item) for item in batch_ids],
    )
    return get_recall(ctx, recall.id)


def _recall(ctx: Context, recall_id: uuid.UUID, *, lock: bool = False) -> Recall:
    query = select(Recall).where(
        Recall.organization_id == ctx.organization_id, Recall.id == recall_id
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    found = ctx.db.scalar(query)
    if found is None:
        raise NotFound("Recall not found.")
    return found


def close_recall(
    ctx: Context, recall_id: uuid.UUID, outcome: str, *, release: bool
) -> RecallDetails:
    """End a recall. The batches stay blocked unless the recall was a mistake."""
    recall = _recall(ctx, recall_id, lock=True)
    if recall.status != "open":
        raise Conflict("This recall is already closed.", code="already_closed")
    recall.status = "closed"
    recall.outcome = outcome
    recall.closed_at = datetime.now(UTC)
    ctx.db.flush()
    if release:
        ids = {
            batch.id
            for _, batch, _, _ in repository.recall_batches(
                ctx.db, ctx.organization_id, [recall.id]
            )
        }
        free = ids - repository.still_recalled(ctx.db, ctx.organization_id, ids)
        if free:
            set_batch_status(ctx, sorted(free), "ok")
    record(
        ctx,
        "recall.closed",
        "recall",
        recall.id,
        number=recall.number,
        outcome=outcome,
        released=release,
    )
    return get_recall(ctx, recall.id)


def _summaries(ctx: Context, recalls: Sequence[Recall]) -> list[RecallSummary]:
    batches = defaultdict(list)
    for recall_id, *row in repository.recall_batches(
        ctx.db, ctx.organization_id, [recall.id for recall in recalls]
    ):
        batches[recall_id].append(_choice(*row))
    return [
        RecallSummary(
            **{
                name: getattr(recall, name)
                for name in RecallSummary.model_fields
                if name != "batches"
            },
            batches=batches[recall.id],
        )
        for recall in recalls
    ]


def list_recalls(ctx: Context) -> list[RecallSummary]:
    _require_enabled(ctx)
    return _summaries(
        ctx,
        list(
            ctx.db.scalars(
                select(Recall)
                .where(Recall.organization_id == ctx.organization_id)
                .order_by(Recall.id.desc())
                .limit(LIST_LIMIT)
            )
        ),
    )


def get_recall(ctx: Context, recall_id: uuid.UUID) -> RecallDetails:
    """Where the recalled batches are, who bought them, and who supplied them."""
    summary = _summaries(ctx, [_recall(ctx, recall_id)])[0]
    known = {batch.id: batch for batch in summary.batches}
    db, organization_id = ctx.db, ctx.organization_id
    units = {
        variant_id: item.variant.unit
        for variant_id, item in get_items(ctx, {b.variant_id for b in summary.batches}).items()
    }
    return RecallDetails(
        **summary.model_dump(),
        in_stock=[
            RecallStock(
                branch_name=branch_name,
                label=known[batch_id].label,
                batch_number=known[batch_id].number,
                quantity=quantity,
                unit=units[known[batch_id].variant_id],
            )
            for branch_name, batch_id, quantity in repository.recalled_stock(
                db, organization_id, known.keys()
            )
        ],
        sold=[
            RecallSale(
                sale_number=sale.number,
                occurred_at=sale.occurred_at,
                label=known[batch_id].label,
                batch_number=known[batch_id].number,
                quantity=quantity,
                customer_name=name,
                customer_phone=phone,
            )
            for sale, batch_id, quantity, name, phone in repository.recalled_sales(
                db, organization_id, known.keys(), LIST_LIMIT
            )
        ],
        supplied=[
            RecallSupply(
                supplier_name=supplier_name,
                receipt_number=receipt.number,
                received_at=receipt.received_at,
                label=line.label,
                batch_number=known[line.batch_id].number,
                quantity=line.quantity * line.units,
            )
            for line, receipt, supplier_name in repository.recalled_supplies(
                db, organization_id, known.keys()
            )
        ],
    )
