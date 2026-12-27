import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import case, or_, select, tuple_
from sqlalchemy.orm import Session

from app.modules.catalog.models import Pack, Product, Variant
from app.modules.catalog.repository import contains
from app.modules.customers.models import Customer
from app.modules.sales.models import Sale


@dataclass(frozen=True)
class PackItem:
    pack: Pack
    variant: Variant
    product: Product

    @property
    def label(self) -> str:
        name = " ".join(filter(None, [self.product.name, self.variant.name]))
        return name if self.pack.name == self.variant.unit else f"{name} ({self.pack.name})"

    @property
    def is_active(self) -> bool:
        return self.pack.is_active and self.variant.is_active and self.product.is_active


def _packs() -> Any:
    return (
        select(Pack, Variant, Product)
        .join(
            Variant,
            (Variant.organization_id == Pack.organization_id) & (Variant.id == Pack.variant_id),
        )
        .join(
            Product,
            (Product.organization_id == Variant.organization_id)
            & (Product.id == Variant.product_id),
        )
    )


def packs_by_id(
    db: Session, organization_id: uuid.UUID, pack_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, PackItem]:
    query = _packs().where(Pack.organization_id == organization_id, Pack.id.in_(set(pack_ids)))
    return {
        pack.id: PackItem(pack, variant, product) for pack, variant, product in db.execute(query)
    }


def search_packs(
    db: Session,
    organization_id: uuid.UUID,
    *,
    search: str | None,
    category_id: uuid.UUID | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[PackItem]:
    """Active packs in name order. An exact barcode or code comes first."""
    query = _packs().where(
        Pack.organization_id == organization_id,
        Pack.is_active,
        Variant.is_active,
        Product.is_active,
    )
    order: list[Any] = [Product.name, Variant.id, Pack.units, Pack.id]
    if category_id:
        query = query.where(Product.category_id == category_id)
    if search:
        for word in search.split():
            query = query.where(
                or_(
                    Product.name.ilike(contains(word)),
                    Product.brand.ilike(contains(word)),
                    Variant.name.ilike(contains(word)),
                    Variant.sku.ilike(contains(word)),
                    Pack.name.ilike(contains(word)),
                    Pack.barcode == word,
                )
            )
        order.insert(0, case((Pack.barcode == search, 0), (Variant.sku == search, 1), else_=2))
    elif cursor:
        after = (
            _packs()
            .with_only_columns(Product.name, Variant.id, Pack.units, Pack.id)
            .where(Pack.organization_id == organization_id, Pack.id == cursor)
        )
        query = query.where(
            tuple_(Product.name, Variant.id, Pack.units, Pack.id) > after.scalar_subquery()
        )
    rows = db.execute(query.order_by(*order).limit(limit))
    return [PackItem(pack, variant, product) for pack, variant, product in rows]


def find_sales(
    db: Session,
    organization_id: uuid.UUID,
    *,
    branch_id: uuid.UUID,
    created_by: uuid.UUID | None,
    customer_id: uuid.UUID | None,
    number: str | None,
    since: datetime | None,
    until: datetime | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[tuple[Sale, str | None]]:
    query = (
        select(Sale, Customer.name)
        .outerjoin(
            Customer,
            (Customer.organization_id == Sale.organization_id) & (Customer.id == Sale.customer_id),
        )
        .where(Sale.organization_id == organization_id, Sale.branch_id == branch_id)
    )
    if created_by:
        query = query.where(Sale.created_by == created_by)
    if customer_id:
        query = query.where(Sale.customer_id == customer_id)
    if number:
        query = query.where(Sale.number.ilike(contains(number)))
    if since:
        query = query.where(Sale.occurred_at >= since)
    if until:
        query = query.where(Sale.occurred_at < until)
    if cursor:
        query = query.where(Sale.id < cursor)
    rows = db.execute(query.order_by(Sale.id.desc()).limit(limit))
    return [(sale, name) for sale, name in rows]
