import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import case, or_, select, tuple_
from sqlalchemy.orm import Session

from app.modules.catalog.models import Pack, PriceChange, Product, Variant


def contains(term: str) -> str:
    """A LIKE pattern in which the person's own % and _ mean themselves."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def find_products(
    db: Session,
    organization_id: uuid.UUID,
    *,
    search: str | None,
    category_id: uuid.UUID | None,
    include_inactive: bool,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[Product]:
    query = select(Product).where(Product.organization_id == organization_id)
    if not include_inactive:
        query = query.where(Product.is_active)
    if category_id:
        query = query.where(Product.category_id == category_id)
    for word in (search or "").split():
        by_code = (
            select(Variant.product_id)
            .outerjoin(
                Pack,
                (Pack.organization_id == Variant.organization_id) & (Pack.variant_id == Variant.id),
            )
            .where(
                Variant.organization_id == organization_id,
                or_(
                    Variant.sku.ilike(contains(word)),
                    Variant.name.ilike(contains(word)),
                    Pack.barcode == word,
                ),
            )
        )
        query = query.where(
            or_(
                Product.name.ilike(contains(word)),
                Product.brand.ilike(contains(word)),
                Product.keywords.ilike(contains(word)),
                Product.id.in_(by_code),
            )
        )
    if cursor:
        after = select(Product.name, Product.id).where(
            Product.organization_id == organization_id, Product.id == cursor
        )
        query = query.where(tuple_(Product.name, Product.id) > after.scalar_subquery())
    return list(db.scalars(query.order_by(Product.name, Product.id).limit(limit)))


def variants_of(
    db: Session, organization_id: uuid.UUID, product_ids: Iterable[uuid.UUID]
) -> list[Variant]:
    return list(
        db.scalars(
            select(Variant)
            .where(
                Variant.organization_id == organization_id, Variant.product_id.in_(set(product_ids))
            )
            .order_by(Variant.id)
        )
    )


def packs_of(
    db: Session, organization_id: uuid.UUID, variant_ids: Iterable[uuid.UUID]
) -> list[Pack]:
    return list(
        db.scalars(
            select(Pack)
            .where(Pack.organization_id == organization_id, Pack.variant_id.in_(set(variant_ids)))
            .order_by(Pack.units, Pack.id)
        )
    )


@dataclass(frozen=True)
class Item:
    """A variant with its product, for modules that need both."""

    variant: Variant
    product: Product

    @property
    def label(self) -> str:
        name = self.variant.name
        return f"{self.product.name} {name}" if name else self.product.name


def items_by_variant(
    db: Session, organization_id: uuid.UUID, variant_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, Item]:
    rows = db.execute(
        select(Variant, Product)
        .join(
            Product,
            (Product.organization_id == Variant.organization_id)
            & (Product.id == Variant.product_id),
        )
        .where(Variant.organization_id == organization_id, Variant.id.in_(set(variant_ids)))
    )
    return {variant.id: Item(variant, product) for variant, product in rows}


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


def joined_packs() -> Any:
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
    query = joined_packs().where(
        Pack.organization_id == organization_id, Pack.id.in_(set(pack_ids))
    )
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
    query = joined_packs().where(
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
                    Product.keywords.ilike(contains(word)),
                    Variant.name.ilike(contains(word)),
                    Variant.sku.ilike(contains(word)),
                    Pack.name.ilike(contains(word)),
                    Pack.barcode == word,
                )
            )
        order.insert(0, case((Pack.barcode == search, 0), (Variant.sku == search, 1), else_=2))
    elif cursor:
        after = (
            joined_packs()
            .with_only_columns(Product.name, Variant.id, Pack.units, Pack.id)
            .where(Pack.organization_id == organization_id, Pack.id == cursor)
        )
        query = query.where(
            tuple_(Product.name, Variant.id, Pack.units, Pack.id) > after.scalar_subquery()
        )
    rows = db.execute(query.order_by(*order).limit(limit))
    return [PackItem(pack, variant, product) for pack, variant, product in rows]


def prices_at(
    db: Session, organization_id: uuid.UUID, pack_ids: Iterable[uuid.UUID], moment: datetime
) -> dict[uuid.UUID, Decimal]:
    """What each pack cost at a past moment."""
    rows = db.execute(
        select(PriceChange.pack_id, PriceChange.new_price)
        .where(
            PriceChange.organization_id == organization_id,
            PriceChange.pack_id.in_(set(pack_ids)),
            PriceChange.created_at <= moment,
        )
        .order_by(PriceChange.id)
    )
    # Later rows replace earlier ones.
    return dict(rows.all())


def packs_for_tills(
    db: Session,
    organization_id: uuid.UUID,
    *,
    since: datetime | None,
    moved: Any,
    cursor: uuid.UUID | None,
    limit: int,
) -> list[PackItem]:
    """Everything on sale, or everything that changed or moved since a moment, by pack ID."""
    query = joined_packs().where(Pack.organization_id == organization_id)
    if since is None:
        query = query.where(Pack.is_active, Variant.is_active, Product.is_active)
    else:
        query = query.where(
            or_(
                Pack.updated_at >= since,
                Variant.updated_at >= since,
                Product.updated_at >= since,
                Variant.id.in_(moved),
            )
        )
    if cursor:
        query = query.where(Pack.id > cursor)
    rows = db.execute(query.order_by(Pack.id).limit(limit))
    return [PackItem(pack, variant, product) for pack, variant, product in rows]
