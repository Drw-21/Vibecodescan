import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import QUANTITY, Base, TenantMixin, tenant_table


class ChangeMixin:
    """When a record last changed, so offline tills can fetch only what is new."""

    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Category(TenantMixin, Base):
    __tablename__ = "categories"
    __table_args__ = tenant_table(UniqueConstraint("organization_id", "name"))

    name: Mapped[str] = mapped_column(String(100))


class Product(ChangeMixin, TenantMixin, Base):
    """What is sold. A product has one or more variants, such as sizes or strengths."""

    __tablename__ = "products"
    __table_args__ = tenant_table(
        CheckConstraint("kind IN ('goods', 'service')", name="kind"),
        CheckConstraint("kind = 'goods' OR NOT track_batches", name="service_batches"),
        Index(None, "organization_id", "name", "id"),
        Index(None, "organization_id", "updated_at"),
        links={"category_id": "categories", "tax_code_id": "tax_codes"},
    )

    name: Mapped[str] = mapped_column(String(200))
    brand: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    # Other words people search by, such as the generic name of a medicine.
    keywords: Mapped[str | None] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20), default="goods")
    category_id: Mapped[uuid.UUID | None]
    tax_code_id: Mapped[uuid.UUID]
    track_batches: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)


class Variant(ChangeMixin, TenantMixin, Base):
    """The thing that is counted in stock, always in its smallest unit."""

    __tablename__ = "variants"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "sku"),
        CheckConstraint("reorder_level >= 0 AND reorder_quantity >= 0", name="reorder"),
        links={"product_id": "products"},
    )

    product_id: Mapped[uuid.UUID]
    name: Mapped[str | None] = mapped_column(String(100))
    sku: Mapped[str | None] = mapped_column(String(60))
    unit: Mapped[str] = mapped_column(String(30), default="piece")
    reorder_level: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))
    reorder_quantity: Mapped[Decimal] = mapped_column(QUANTITY, default=Decimal("0"))
    is_active: Mapped[bool] = mapped_column(default=True)


class Pack(ChangeMixin, TenantMixin, Base):
    """A way of selling a variant: one tablet, a strip of 10, a box of 100."""

    __tablename__ = "packs"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "variant_id", "name"),
        Index(
            "uq_packs_organization_id_barcode",
            "organization_id",
            "barcode",
            unique=True,
            postgresql_where=text("barcode IS NOT NULL"),
        ),
        CheckConstraint("units > 0", name="units"),
        CheckConstraint("price >= 0", name="price"),
        links={"variant_id": "variants"},
    )

    variant_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(50))
    units: Mapped[Decimal] = mapped_column(QUANTITY)
    price: Mapped[Decimal]
    barcode: Mapped[str | None] = mapped_column(String(60))
    is_active: Mapped[bool] = mapped_column(default=True)


class PriceChange(TenantMixin, Base):
    __tablename__ = "price_changes"
    __table_args__ = tenant_table(links={"pack_id": "packs"})

    pack_id: Mapped[uuid.UUID]
    old_price: Mapped[Decimal | None]
    new_price: Mapped[Decimal]
    changed_by: Mapped[uuid.UUID | None]
