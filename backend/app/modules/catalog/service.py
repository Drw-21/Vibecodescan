import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.hooks import Hook
from app.core.ids import new_id
from app.modules.audit.service import record
from app.modules.catalog import repository
from app.modules.catalog.models import Category, Pack, PriceChange, Product, Variant
from app.modules.catalog.schemas import (
    CategoryInput,
    PackCreate,
    PackOption,
    PackOutput,
    PackUpdate,
    ProductCreate,
    ProductOutput,
    ProductUpdate,
    VariantCreate,
    VariantOutput,
    VariantUpdate,
)
from app.modules.organizations.service import apply_changes
from app.modules.taxes import service as taxes

# Lets the stock module refuse a change that would lose track of existing batches.
batch_tracking_changing: Hook[[Context, uuid.UUID]] = Hook("batch_tracking_changing")

_CANNOT_BE_EMPTY = {
    "name": "Name",
    "unit": "Unit",
    "price": "Price",
    "tax_code_id": "Tax type",
    "track_batches": "Batch tracking",
    "reorder_level": "Reorder level",
    "reorder_quantity": "Reorder quantity",
    "is_active": "Status",
}


def _change(target: Any, changes: dict[str, Any], *, optional: set[str]) -> dict[str, Any]:
    for name, label in _CANNOT_BE_EMPTY.items():
        if name in changes and changes[name] is None and name not in optional:
            raise RuleViolation(f"{label} cannot be empty.")
    changed = {name: value for name, value in changes.items() if getattr(target, name) != value}
    for name, value in changed.items():
        setattr(target, name, value)
    return changed


def list_categories(ctx: Context) -> list[Category]:
    query = select(Category).where(Category.organization_id == ctx.organization_id)
    return list(ctx.db.scalars(query.order_by(Category.name)))


def _category(ctx: Context, category_id: uuid.UUID) -> Category:
    category = ctx.db.scalar(
        select(Category).where(
            Category.organization_id == ctx.organization_id, Category.id == category_id
        )
    )
    if category is None:
        raise NotFound("Category not found.")
    return category


def create_category(ctx: Context, data: CategoryInput) -> Category:
    if any(item.name.lower() == data.name.lower() for item in list_categories(ctx)):
        raise Conflict("This category already exists.", code="name_taken")
    category = Category(organization_id=ctx.organization_id, name=data.name)
    ctx.db.add(category)
    ctx.db.flush()
    record(ctx, "category.created", "category", category.id, name=category.name)
    return category


def rename_category(ctx: Context, category_id: uuid.UUID, data: CategoryInput) -> Category:
    category = _category(ctx, category_id)
    if apply_changes(category, data.model_dump()):
        record(ctx, "category.renamed", "category", category.id, name=category.name)
        ctx.db.flush()
    return category


def list_products(
    ctx: Context,
    *,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    include_inactive: bool = False,
    cursor: uuid.UUID | None = None,
    limit: int = 50,
) -> list[ProductOutput]:
    products = repository.find_products(
        ctx.db,
        ctx.organization_id,
        search=search,
        category_id=category_id,
        include_inactive=include_inactive,
        cursor=cursor,
        limit=limit,
    )
    return describe(ctx, products)


def describe(ctx: Context, products: Iterable[Product]) -> list[ProductOutput]:
    products = list(products)
    variants = repository.variants_of(ctx.db, ctx.organization_id, [item.id for item in products])
    packs: dict[uuid.UUID, list[PackOutput]] = {item.id: [] for item in variants}
    for pack in repository.packs_of(ctx.db, ctx.organization_id, packs):
        packs[pack.variant_id].append(PackOutput.model_validate(pack))
    by_product: dict[uuid.UUID, list[VariantOutput]] = {item.id: [] for item in products}
    for item in variants:
        by_product[item.product_id].append(
            VariantOutput(**_columns(item, VariantOutput, "packs"), packs=packs[item.id])
        )
    return [
        ProductOutput(**_columns(item, ProductOutput, "variants"), variants=by_product[item.id])
        for item in products
    ]


def _columns(row: Any, output: Any, *without: str) -> dict[str, Any]:
    return {name: getattr(row, name) for name in output.model_fields if name not in without}


def _product(ctx: Context, product_id: uuid.UUID) -> Product:
    product = ctx.db.scalar(
        select(Product).where(
            Product.organization_id == ctx.organization_id, Product.id == product_id
        )
    )
    if product is None:
        raise NotFound("Product not found.")
    return product


def get_product(ctx: Context, product_id: uuid.UUID) -> ProductOutput:
    return describe(ctx, [_product(ctx, product_id)])[0]


def get_items(ctx: Context, variant_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, repository.Item]:
    """Variants with their products. Refuses if any is missing."""
    wanted = set(variant_ids)
    found = repository.items_by_variant(ctx.db, ctx.organization_id, wanted)
    if len(found) != len(wanted):
        raise NotFound("Product not found.")
    return found


def create_product(ctx: Context, data: ProductCreate) -> ProductOutput:
    if data.kind == "service" and data.track_batches:
        raise RuleViolation("Services have no batches.")
    if data.category_id:
        _category(ctx, data.category_id)
    tax_code = (
        taxes.get_code(ctx, data.tax_code_id) if data.tax_code_id else taxes.default_code(ctx)
    )
    product = Product(
        id=new_id(),
        organization_id=ctx.organization_id,
        tax_code_id=tax_code.id,
        **data.model_dump(exclude={"variants", "tax_code_id"}),
    )
    ctx.db.add(product)
    ctx.db.flush()
    for variant in data.variants:
        _add_variant(ctx, product.id, variant)
    record(ctx, "product.created", "product", product.id, name=product.name)
    return describe(ctx, [product])[0]


def update_product(ctx: Context, product_id: uuid.UUID, data: ProductUpdate) -> ProductOutput:
    product = _product(ctx, product_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("category_id"):
        _category(ctx, changes["category_id"])
    if changes.get("tax_code_id"):
        taxes.get_code(ctx, changes["tax_code_id"])
    if changes.get("track_batches", product.track_batches) != product.track_batches:
        if product.kind == "service":
            raise RuleViolation("Services have no batches.")
        batch_tracking_changing(ctx, product.id)
    changed = _change(product, changes, optional=set())
    if changed:
        record(ctx, "product.updated", "product", product.id, changes=changed)
    ctx.db.flush()
    ctx.db.refresh(product)
    return describe(ctx, [product])[0]


def set_keywords(ctx: Context, product_id: uuid.UUID, keywords: str | None) -> None:
    """Other words to find a product by. Filled in by add-ons."""
    _product(ctx, product_id).keywords = keywords
    ctx.db.flush()


def _add_variant(ctx: Context, product_id: uuid.UUID, data: VariantCreate) -> Variant:
    if data.sku and _taken(ctx, Variant.sku, data.sku):
        raise Conflict(f"Product code {data.sku} is already used.", code="sku_taken")
    variant = Variant(
        id=new_id(),
        organization_id=ctx.organization_id,
        product_id=product_id,
        **data.model_dump(exclude={"packs"}),
    )
    ctx.db.add(variant)
    ctx.db.flush()
    for pack in data.packs:
        _add_pack(ctx, variant.id, pack)
    return variant


def _taken(ctx: Context, column: Any, value: str, except_id: uuid.UUID | None = None) -> bool:
    model = column.class_
    query = select(model.id).where(model.organization_id == ctx.organization_id, column == value)
    return ctx.db.scalar(query.where(model.id != (except_id or uuid.UUID(int=0)))) is not None


def _check_barcode(ctx: Context, barcode: str | None, except_id: uuid.UUID | None = None) -> None:
    if barcode and _taken(ctx, Pack.barcode, barcode, except_id):
        raise Conflict(f"Barcode {barcode} is already used.", code="barcode_taken")


def _add_pack(ctx: Context, variant_id: uuid.UUID, data: PackCreate) -> Pack:
    _check_barcode(ctx, data.barcode)
    pack = Pack(
        id=new_id(),
        organization_id=ctx.organization_id,
        variant_id=variant_id,
        **data.model_dump(),
    )
    ctx.db.add(pack)
    ctx.db.flush()
    _record_price(ctx, pack, None)
    return pack


def _record_price(ctx: Context, pack: Pack, old_price: Any) -> None:
    ctx.db.add(
        PriceChange(
            organization_id=ctx.organization_id,
            pack_id=pack.id,
            old_price=old_price,
            new_price=pack.price,
            changed_by=ctx.user_id,
        )
    )


def create_variant(ctx: Context, product_id: uuid.UUID, data: VariantCreate) -> ProductOutput:
    product = _product(ctx, product_id)
    variant = _add_variant(ctx, product.id, data)
    record(ctx, "variant.created", "variant", variant.id, name=data.name)
    return describe(ctx, [product])[0]


def update_variant(ctx: Context, variant_id: uuid.UUID, data: VariantUpdate) -> ProductOutput:
    item = get_items(ctx, [variant_id])[variant_id]
    if data.sku and _taken(ctx, Variant.sku, data.sku, variant_id):
        raise Conflict(f"Product code {data.sku} is already used.", code="sku_taken")
    changed = _change(item.variant, data.model_dump(exclude_unset=True), optional={"name"})
    if changed:
        record(ctx, "variant.updated", "variant", variant_id, changes=changed)
    ctx.db.flush()
    return describe(ctx, [item.product])[0]


def create_pack(ctx: Context, variant_id: uuid.UUID, data: PackCreate) -> ProductOutput:
    item = get_items(ctx, [variant_id])[variant_id]
    names = {
        pack.name.lower() for pack in repository.packs_of(ctx.db, ctx.organization_id, [variant_id])
    }
    if data.name.lower() in names:
        raise Conflict("This pack name is already used.", code="name_taken")
    pack = _add_pack(ctx, variant_id, data)
    record(ctx, "pack.created", "pack", pack.id, name=pack.name, price=pack.price)
    return describe(ctx, [item.product])[0]


def update_pack(ctx: Context, pack_id: uuid.UUID, data: PackUpdate) -> ProductOutput:
    pack = ctx.db.scalar(
        select(Pack).where(Pack.organization_id == ctx.organization_id, Pack.id == pack_id)
    )
    if pack is None:
        raise NotFound("Pack not found.")
    _check_barcode(ctx, data.barcode, pack.id)
    old_price = pack.price
    changed = _change(pack, data.model_dump(exclude_unset=True), optional=set())
    if "price" in changed:
        _record_price(ctx, pack, old_price)
        changed["old_price"] = old_price
    if changed:
        record(ctx, "pack.updated", "pack", pack.id, changes=changed)
    ctx.db.flush()
    item = get_items(ctx, [pack.variant_id])[pack.variant_id]
    return describe(ctx, [item.product])[0]


def price_history(ctx: Context, pack_id: uuid.UUID) -> list[PriceChange]:
    return list(
        ctx.db.scalars(
            select(PriceChange)
            .where(
                PriceChange.organization_id == ctx.organization_id, PriceChange.pack_id == pack_id
            )
            .order_by(PriceChange.id.desc())
            .limit(100)
        )
    )


def search_stock_packs(ctx: Context, search: str, limit: int) -> list[PackOption]:
    """Packs of goods, not services. An exact barcode comes first."""
    items = repository.search_packs(
        ctx.db, ctx.organization_id, search=search, category_id=None, cursor=None, limit=limit
    )
    return [
        PackOption(
            id=item.pack.id,
            variant_id=item.variant.id,
            label=item.label,
            unit=item.variant.unit,
            units=item.pack.units,
            track_batches=item.product.track_batches,
        )
        for item in items
        if item.product.kind != "service"
    ]
