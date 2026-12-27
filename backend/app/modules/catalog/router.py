import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.catalog import service
from app.modules.catalog.schemas import (
    CategoryInput,
    CategoryOutput,
    PackCreate,
    PackOption,
    PackUpdate,
    PriceChangeOutput,
    ProductCreate,
    ProductOutput,
    ProductUpdate,
    VariantCreate,
    VariantUpdate,
)
from app.modules.platform.service import run_once

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Products"])
VIEW = Permission.PRODUCTS_VIEW
MANAGE = Permission.PRODUCTS_MANAGE


@router.get("/categories")
def list_categories(ctx: Context = allowed(VIEW)) -> list[CategoryOutput]:
    return [CategoryOutput.model_validate(item) for item in service.list_categories(ctx)]


@router.post("/categories", status_code=201)
def create_category(data: CategoryInput, ctx: Context = allowed(MANAGE)) -> CategoryOutput:
    return CategoryOutput.model_validate(service.create_category(ctx, data))


@router.patch("/categories/{category_id}")
def rename_category(
    category_id: uuid.UUID, data: CategoryInput, ctx: Context = allowed(MANAGE)
) -> CategoryOutput:
    return CategoryOutput.model_validate(service.rename_category(ctx, category_id, data))


@router.get("/products")
def list_products(
    ctx: Context = allowed(VIEW),
    search: Annotated[str | None, Query(max_length=100)] = None,
    category_id: uuid.UUID | None = None,
    include_inactive: bool = False,
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[ProductOutput]:
    rows = service.list_products(
        ctx,
        search=search,
        category_id=category_id,
        include_inactive=include_inactive,
        cursor=cursor,
        limit=limit + 1,
    )
    return Page.of(rows, limit)


@router.post("/products", status_code=201)
def create_product(
    data: ProductCreate, key: IdempotencyKey = None, ctx: Context = allowed(MANAGE)
) -> ProductOutput:
    return run_once(
        ctx, "product", key, data, ProductOutput, lambda: service.create_product(ctx, data)
    )


@router.get("/products/{product_id}")
def read_product(product_id: uuid.UUID, ctx: Context = allowed(VIEW)) -> ProductOutput:
    return service.get_product(ctx, product_id)


@router.patch("/products/{product_id}")
def update_product(
    product_id: uuid.UUID, data: ProductUpdate, ctx: Context = allowed(MANAGE)
) -> ProductOutput:
    return service.update_product(ctx, product_id, data)


@router.post("/products/{product_id}/variants", status_code=201)
def create_variant(
    product_id: uuid.UUID, data: VariantCreate, ctx: Context = allowed(MANAGE)
) -> ProductOutput:
    return service.create_variant(ctx, product_id, data)


@router.patch("/variants/{variant_id}")
def update_variant(
    variant_id: uuid.UUID, data: VariantUpdate, ctx: Context = allowed(MANAGE)
) -> ProductOutput:
    return service.update_variant(ctx, variant_id, data)


@router.post("/variants/{variant_id}/packs", status_code=201)
def create_pack(
    variant_id: uuid.UUID, data: PackCreate, ctx: Context = allowed(MANAGE)
) -> ProductOutput:
    return service.create_pack(ctx, variant_id, data)


@router.patch("/packs/{pack_id}")
def update_pack(
    pack_id: uuid.UUID, data: PackUpdate, ctx: Context = allowed(MANAGE)
) -> ProductOutput:
    return service.update_pack(ctx, pack_id, data)


@router.get("/packs/{pack_id}/prices")
def list_price_history(pack_id: uuid.UUID, ctx: Context = allowed(VIEW)) -> list[PriceChangeOutput]:
    return [PriceChangeOutput.model_validate(item) for item in service.price_history(ctx, pack_id)]


@router.get("/packs")
def search_packs(
    search: Annotated[str, Query(min_length=1, max_length=100)],
    ctx: Context = allowed(VIEW),
    limit: Annotated[int, Query(ge=1, le=50)] = 8,
) -> list[PackOption]:
    return service.search_stock_packs(ctx, search, limit)
