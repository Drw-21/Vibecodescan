import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import IdempotencyKey, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.accounting.schemas import StatementLine
from app.modules.platform.service import run_once
from app.modules.purchasing import service
from app.modules.purchasing.schemas import (
    CancelInput,
    InvoiceInput,
    InvoiceOutput,
    OrderInput,
    OrderOutput,
    OrderStatus,
    PurchaseReturnInput,
    PurchaseReturnOutput,
    ReceiptInput,
    ReceiptOutput,
    SupplierCreate,
    SupplierOutput,
    SupplierPaymentInput,
    SupplierPaymentOutput,
    SupplierPrice,
    SupplierUpdate,
)

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Purchasing"])
VIEW = Permission.PURCHASING_VIEW
MANAGE = Permission.PURCHASING_MANAGE
PAY = Permission.PURCHASING_PAY
Limit = Annotated[int, Query(ge=1, le=200)]


@router.get("/suppliers")
def list_suppliers(
    ctx: Context = allowed(VIEW),
    search: Annotated[str | None, Query(max_length=100)] = None,
    cursor: uuid.UUID | None = None,
    limit: Limit = 100,
) -> Page[SupplierOutput]:
    after = str(cursor) if cursor else None
    return Page.of(service.list_suppliers(ctx, search=search, cursor=after, limit=limit + 1), limit)


@router.post("/suppliers", status_code=201)
def create_supplier(data: SupplierCreate, ctx: Context = allowed(MANAGE)) -> SupplierOutput:
    return service.create_supplier(ctx, data)


@router.get("/suppliers/{supplier_id}")
def read_supplier(supplier_id: uuid.UUID, ctx: Context = allowed(VIEW)) -> SupplierOutput:
    return service.get_supplier(ctx, supplier_id)


@router.patch("/suppliers/{supplier_id}")
def update_supplier(
    supplier_id: uuid.UUID, data: SupplierUpdate, ctx: Context = allowed(MANAGE)
) -> SupplierOutput:
    return service.update_supplier(ctx, supplier_id, data)


@router.get("/suppliers/{supplier_id}/statement")
def read_statement(
    supplier_id: uuid.UUID,
    ctx: Context = allowed(Permission.COSTS_VIEW),
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[StatementLine]:
    rows = service.supplier_statement(ctx, supplier_id, cursor=cursor, limit=limit + 1)
    return Page.of(rows, limit)


@router.get("/suppliers/{supplier_id}/payments")
def list_payments(
    supplier_id: uuid.UUID,
    ctx: Context = allowed(PAY),
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[SupplierPaymentOutput]:
    return Page.of(service.list_payments(ctx, supplier_id, cursor=cursor, limit=limit + 1), limit)


@router.get("/variants/{variant_id}/supplier-prices")
def list_supplier_prices(
    variant_id: uuid.UUID, ctx: Context = allowed(Permission.COSTS_VIEW)
) -> list[SupplierPrice]:
    """What this item cost on past deliveries, newest first."""
    return service.supplier_prices(ctx, variant_id)


@router.get("/purchase-orders")
def list_orders(
    branch_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    supplier_id: uuid.UUID | None = None,
    status: OrderStatus | None = None,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[OrderOutput]:
    rows = service.list_orders(
        ctx, branch_id, supplier_id=supplier_id, status=status, cursor=cursor, limit=limit + 1
    )
    return Page.of(rows, limit)


@router.post("/purchase-orders", status_code=201)
def create_order(
    data: OrderInput, key: IdempotencyKey = None, ctx: Context = allowed(MANAGE)
) -> OrderOutput:
    return run_once(
        ctx, "purchase_order", key, data, OrderOutput, lambda: service.save_order(ctx, data)
    )


@router.get("/purchase-orders/{order_id}")
def read_order(order_id: uuid.UUID, ctx: Context = allowed(VIEW)) -> OrderOutput:
    return service.get_order(ctx, order_id)


@router.put("/purchase-orders/{order_id}")
def replace_order(
    order_id: uuid.UUID, data: OrderInput, ctx: Context = allowed(MANAGE)
) -> OrderOutput:
    return service.save_order(ctx, data, order_id)


@router.post("/purchase-orders/{order_id}/place")
def place_order(order_id: uuid.UUID, ctx: Context = allowed(MANAGE)) -> OrderOutput:
    return service.place_order(ctx, order_id)


@router.post("/purchase-orders/{order_id}/close")
def close_order(order_id: uuid.UUID, ctx: Context = allowed(MANAGE)) -> OrderOutput:
    return service.close_order(ctx, order_id)


@router.get("/goods-receipts")
def list_receipts(
    branch_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    supplier_id: uuid.UUID | None = None,
    not_invoiced: bool = False,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[ReceiptOutput]:
    rows = service.list_receipts(
        ctx,
        branch_id,
        supplier_id=supplier_id,
        not_invoiced=not_invoiced,
        cursor=cursor,
        limit=limit + 1,
    )
    return Page.of(rows, limit)


@router.post("/goods-receipts", status_code=201)
def receive_goods(
    data: ReceiptInput,
    key: IdempotencyKey = None,
    ctx: Context = allowed(Permission.PURCHASING_RECEIVE),
) -> ReceiptOutput:
    return run_once(
        ctx, "goods_receipt", key, data, ReceiptOutput, lambda: service.receive_goods(ctx, data)
    )


@router.get("/supplier-invoices")
def list_invoices(
    ctx: Context = allowed(PAY),
    supplier_id: uuid.UUID | None = None,
    unpaid_only: bool = False,
    cursor: uuid.UUID | None = None,
    limit: Limit = 50,
) -> Page[InvoiceOutput]:
    rows = service.list_invoices(
        ctx, supplier_id=supplier_id, unpaid_only=unpaid_only, cursor=cursor, limit=limit + 1
    )
    return Page.of(rows, limit)


@router.post("/supplier-invoices", status_code=201)
def create_invoice(
    data: InvoiceInput, key: IdempotencyKey = None, ctx: Context = allowed(PAY)
) -> InvoiceOutput:
    return run_once(
        ctx, "supplier_invoice", key, data, InvoiceOutput, lambda: service.create_invoice(ctx, data)
    )


@router.post("/supplier-invoices/{invoice_id}/cancel")
def cancel_invoice(
    invoice_id: uuid.UUID, data: CancelInput, ctx: Context = allowed(PAY)
) -> InvoiceOutput:
    return service.cancel_invoice(ctx, invoice_id, data.reason)


@router.post("/supplier-payments", status_code=201)
def pay_supplier(
    data: SupplierPaymentInput, key: IdempotencyKey = None, ctx: Context = allowed(PAY)
) -> SupplierPaymentOutput:
    return run_once(
        ctx,
        "supplier_payment",
        key,
        data,
        SupplierPaymentOutput,
        lambda: service.pay_supplier(ctx, data),
    )


@router.post("/supplier-payments/{payment_id}/cancel")
def cancel_payment(
    payment_id: uuid.UUID, data: CancelInput, ctx: Context = allowed(PAY)
) -> SupplierPaymentOutput:
    return service.cancel_payment(ctx, payment_id, data.reason)


@router.post("/purchase-returns", status_code=201)
def return_goods(
    data: PurchaseReturnInput, key: IdempotencyKey = None, ctx: Context = allowed(MANAGE)
) -> PurchaseReturnOutput:
    return run_once(
        ctx,
        "purchase_return",
        key,
        data,
        PurchaseReturnOutput,
        lambda: service.return_goods(ctx, data),
    )
