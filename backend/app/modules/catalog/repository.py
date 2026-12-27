import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import or_, select, tuple_
from sqlalchemy.orm import Session

from app.modules.catalog.models import Pack, Product, Variant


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
