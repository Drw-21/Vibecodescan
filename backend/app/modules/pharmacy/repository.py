import uuid
from collections.abc import Collection
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.authentication.models import User
from app.modules.catalog.models import Product, Variant
from app.modules.catalog.repository import contains
from app.modules.customers.models import Customer
from app.modules.inventory.models import Batch, StockBalance
from app.modules.members.models import Membership
from app.modules.organizations.models import Branch
from app.modules.pharmacy.models import (
    Dispensing,
    Medicine,
    MedicineClass,
    Prescription,
    Recall,
    RecallBatch,
)
from app.modules.purchasing.models import GoodsReceipt, GoodsReceiptLine, Supplier
from app.modules.sales.models import Sale, SaleLine, SaleLineBatch


def same(left: Any, right: Any, column: Any) -> Any:
    """Join ``right`` to the row that ``column`` of ``left`` points to."""
    return (right.organization_id == left.organization_id) & (right.id == column)


def restricted(
    db: Session, organization_id: uuid.UUID, variant_ids: Collection[uuid.UUID] | None = None
) -> list[tuple[uuid.UUID, MedicineClass]]:
    """Items whose class asks for something before they are sold."""
    query = (
        select(Variant.id, MedicineClass)
        .join(
            Medicine,
            (Medicine.organization_id == Variant.organization_id)
            & (Medicine.product_id == Variant.product_id),
        )
        .join(MedicineClass, same(Medicine, MedicineClass, Medicine.class_id))
        .where(
            Variant.organization_id == organization_id,
            or_(
                MedicineClass.needs_prescription,
                MedicineClass.needs_pharmacist,
                MedicineClass.in_register,
            ),
        )
    )
    if variant_ids is not None:
        query = query.where(Variant.id.in_(variant_ids))
    return list(db.execute(query).tuples())


def medicines(
    db: Session,
    organization_id: uuid.UUID,
    *,
    search: str | None,
    missing_only: bool,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[tuple[Product, Medicine | None]]:
    query = (
        select(Product, Medicine)
        .outerjoin(
            Medicine,
            (Medicine.organization_id == Product.organization_id)
            & (Medicine.product_id == Product.id),
        )
        .where(
            Product.organization_id == organization_id, Product.is_active, Product.kind == "goods"
        )
    )
    for word in (search or "").split():
        query = query.where(
            or_(
                Product.name.ilike(contains(word)),
                Product.brand.ilike(contains(word)),
                Product.keywords.ilike(contains(word)),
            )
        )
    if missing_only:
        query = query.where(Medicine.id.is_(None))
    if cursor:
        query = query.where(Product.id < cursor)
    return list(db.execute(query.order_by(Product.id.desc()).limit(limit)).tuples())


def register(
    db: Session,
    organization_id: uuid.UUID,
    *,
    branch_id: uuid.UUID,
    start: datetime,
    end: datetime,
    everything: bool,
    limit: int,
) -> list[Any]:
    query = (
        select(Dispensing, MedicineClass.name, Sale.number, Prescription, User.full_name)
        .join(MedicineClass, same(Dispensing, MedicineClass, Dispensing.class_id))
        .join(Sale, same(Dispensing, Sale, Dispensing.sale_id))
        .outerjoin(Prescription, same(Dispensing, Prescription, Dispensing.prescription_id))
        .outerjoin(Membership, same(Dispensing, Membership, Dispensing.approved_by))
        .outerjoin(User, User.id == Membership.user_id)
        .where(
            Dispensing.organization_id == organization_id,
            Dispensing.branch_id == branch_id,
            Dispensing.occurred_at >= start,
            Dispensing.occurred_at < end,
        )
    )
    if not everything:
        query = query.where(or_(Dispensing.in_register, Dispensing.missing.is_not(None)))
    return list(
        db.execute(query.order_by(Dispensing.occurred_at.desc(), Dispensing.id).limit(limit))
    )


def batches_of(db: Session, organization_id: uuid.UUID, search: str, limit: int) -> list[Any]:
    """Batches ever held, also those with nothing left in stock."""
    query = (
        select(Batch, Variant, Product)
        .join(Variant, same(Batch, Variant, Batch.variant_id))
        .join(Product, same(Variant, Product, Variant.product_id))
        .where(Batch.organization_id == organization_id)
    )
    for word in search.split():
        query = query.where(
            or_(
                Batch.number.ilike(contains(word)),
                Product.name.ilike(contains(word)),
                Product.keywords.ilike(contains(word)),
                Variant.name.ilike(contains(word)),
            )
        )
    return list(db.execute(query.order_by(Batch.id.desc()).limit(limit)))


def recall_batches(
    db: Session, organization_id: uuid.UUID, recall_ids: Collection[uuid.UUID]
) -> list[Any]:
    return list(
        db.execute(
            select(RecallBatch.recall_id, Batch, Variant, Product)
            .join(Batch, same(RecallBatch, Batch, RecallBatch.batch_id))
            .join(Variant, same(Batch, Variant, Batch.variant_id))
            .join(Product, same(Variant, Product, Variant.product_id))
            .where(
                RecallBatch.organization_id == organization_id,
                RecallBatch.recall_id.in_(recall_ids),
            )
            .order_by(Product.name, Batch.number)
        )
    )


def still_recalled(
    db: Session, organization_id: uuid.UUID, batch_ids: Collection[uuid.UUID]
) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(RecallBatch.batch_id)
            .join(Recall, same(RecallBatch, Recall, RecallBatch.recall_id))
            .where(
                RecallBatch.organization_id == organization_id,
                RecallBatch.batch_id.in_(batch_ids),
                Recall.status == "open",
            )
        )
    )


def recalled_stock(
    db: Session, organization_id: uuid.UUID, batch_ids: Collection[uuid.UUID]
) -> list[Any]:
    return list(
        db.execute(
            select(Branch.name, StockBalance.batch_id, StockBalance.quantity)
            .join(Branch, same(StockBalance, Branch, StockBalance.branch_id))
            .where(
                StockBalance.organization_id == organization_id,
                StockBalance.batch_id.in_(batch_ids),
                StockBalance.quantity > 0,
            )
            .order_by(Branch.name)
        )
    )


def recalled_sales(
    db: Session, organization_id: uuid.UUID, batch_ids: Collection[uuid.UUID], limit: int
) -> list[Any]:
    left = SaleLineBatch.quantity - SaleLineBatch.restocked
    return list(
        db.execute(
            select(Sale, SaleLineBatch.batch_id, func.sum(left), Customer.name, Customer.phone)
            .select_from(SaleLineBatch)
            .join(SaleLine, same(SaleLineBatch, SaleLine, SaleLineBatch.sale_line_id))
            .join(Sale, same(SaleLine, Sale, SaleLine.sale_id))
            .outerjoin(Customer, same(Sale, Customer, Sale.customer_id))
            .where(
                SaleLineBatch.organization_id == organization_id,
                SaleLineBatch.batch_id.in_(batch_ids),
                left > 0,
            )
            .group_by(Sale.id, SaleLineBatch.batch_id, Customer.name, Customer.phone)
            .order_by(Sale.occurred_at.desc())
            .limit(limit)
        )
    )


def recalled_supplies(
    db: Session, organization_id: uuid.UUID, batch_ids: Collection[uuid.UUID]
) -> list[Any]:
    return list(
        db.execute(
            select(GoodsReceiptLine, GoodsReceipt, Supplier.name)
            .join(GoodsReceipt, same(GoodsReceiptLine, GoodsReceipt, GoodsReceiptLine.receipt_id))
            .join(Supplier, same(GoodsReceipt, Supplier, GoodsReceipt.supplier_id))
            .where(
                GoodsReceiptLine.organization_id == organization_id,
                GoodsReceiptLine.batch_id.in_(batch_ids),
            )
            .order_by(GoodsReceipt.received_at.desc())
        )
    )
