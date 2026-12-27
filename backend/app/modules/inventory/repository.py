import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.modules.catalog.models import Pack, Product, Variant
from app.modules.catalog.repository import contains
from app.modules.inventory.models import Batch, StockBalance, StockCost, StockMovement


def _sellable(day: date) -> Any:
    return or_(
        StockBalance.batch_id.is_(None),
        and_(Batch.status == "ok", or_(Batch.expiry_date.is_(None), Batch.expiry_date >= day)),
    )


def _joined_batches(query: Any) -> Any:
    return query.outerjoin(
        Batch,
        (Batch.organization_id == StockBalance.organization_id)
        & (Batch.id == StockBalance.batch_id),
    )


def stock_levels(
    db: Session,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID,
    day: date,
    *,
    search: str | None = None,
    low_only: bool = False,
    variant_ids: set[uuid.UUID] | None = None,
    cursor: uuid.UUID | None = None,
    limit: int | None = None,
) -> list[Any]:
    """On-hand and sellable quantity of each active item at a branch, in name order."""
    totals = (
        _joined_batches(
            select(
                StockBalance.variant_id,
                func.sum(StockBalance.quantity).label("on_hand"),
                func.greatest(
                    func.sum(case((_sellable(day), StockBalance.quantity), else_=0)), 0
                ).label("sellable"),
            )
        )
        .where(StockBalance.organization_id == organization_id, StockBalance.branch_id == branch_id)
        .group_by(StockBalance.variant_id)
        .subquery()
    )
    sellable = func.coalesce(totals.c.sellable, Decimal("0"))
    query = (
        select(
            Variant,
            Product,
            func.coalesce(totals.c.on_hand, Decimal("0")).label("on_hand"),
            sellable.label("sellable"),
            StockCost,
        )
        .join(
            Product,
            (Product.organization_id == Variant.organization_id)
            & (Product.id == Variant.product_id),
        )
        .outerjoin(totals, totals.c.variant_id == Variant.id)
        .outerjoin(
            StockCost,
            (StockCost.organization_id == Variant.organization_id)
            & (StockCost.variant_id == Variant.id)
            & (StockCost.branch_id == branch_id),
        )
        .where(
            Variant.organization_id == organization_id,
            Product.kind == "goods",
            or_(
                and_(Variant.is_active, Product.is_active),
                func.coalesce(totals.c.on_hand, 0) != 0,
            ),
        )
    )
    for word in (search or "").split():
        by_barcode = select(Pack.variant_id).where(
            Pack.organization_id == organization_id, Pack.barcode == word
        )
        query = query.where(
            or_(
                Product.name.ilike(contains(word)),
                Product.keywords.ilike(contains(word)),
                Variant.name.ilike(contains(word)),
                Variant.sku.ilike(contains(word)),
                Variant.id.in_(by_barcode),
            )
        )
    if low_only:
        query = query.where(Variant.reorder_level > 0, sellable <= Variant.reorder_level)
    if variant_ids is not None:
        query = query.where(Variant.id.in_(variant_ids))
    if cursor:
        after = (
            select(Product.name, Variant.id)
            .join(
                Product,
                (Product.organization_id == Variant.organization_id)
                & (Product.id == Variant.product_id),
            )
            .where(Variant.organization_id == organization_id, Variant.id == cursor)
        )
        query = query.where(tuple_(Product.name, Variant.id) > after.scalar_subquery())
    return list(db.execute(query.order_by(Product.name, Variant.id).limit(limit)))


def batches(
    db: Session,
    organization_id: uuid.UUID,
    branch_id: uuid.UUID,
    *,
    variant_id: uuid.UUID | None = None,
    expiring_by: date | None = None,
    limit: int = 500,
) -> list[Any]:
    """Batches with stock at a branch, earliest expiry first."""
    query = (
        _joined_batches(select(StockBalance, Batch, Variant, Product))
        .join(
            Variant,
            (Variant.organization_id == StockBalance.organization_id)
            & (Variant.id == StockBalance.variant_id),
        )
        .join(
            Product,
            (Product.organization_id == Variant.organization_id)
            & (Product.id == Variant.product_id),
        )
        .where(
            StockBalance.organization_id == organization_id,
            StockBalance.branch_id == branch_id,
            StockBalance.quantity != 0,
        )
    )
    if variant_id:
        query = query.where(StockBalance.variant_id == variant_id)
    if expiring_by:
        query = query.where(Batch.expiry_date <= expiring_by)
    return list(
        db.execute(query.order_by(Batch.expiry_date.asc().nulls_last(), Product.name).limit(limit))
    )


def batch_numbers(
    db: Session, organization_id: uuid.UUID, batch_ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    rows = db.execute(
        select(Batch.id, Batch.number).where(
            Batch.organization_id == organization_id, Batch.id.in_(batch_ids)
        )
    )
    return dict(list(rows))


def movements(
    db: Session,
    organization_id: uuid.UUID,
    *,
    branch_id: uuid.UUID,
    variant_id: uuid.UUID | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[StockMovement]:
    query = select(StockMovement).where(
        StockMovement.organization_id == organization_id, StockMovement.branch_id == branch_id
    )
    if variant_id:
        query = query.where(StockMovement.variant_id == variant_id)
    if cursor:
        query = query.where(StockMovement.id < cursor)
    return list(db.scalars(query.order_by(StockMovement.id.desc()).limit(limit)))
