"""The one place that knows every module: endpoints, hooks and background handlers."""

from fastapi import APIRouter

from app.modules.accounting.router import router as accounting_router
from app.modules.accounting.service import seed_accounts
from app.modules.analyst.router import router as analyst_router
from app.modules.audit.router import router as audit_router
from app.modules.authentication.router import router as authentication_router
from app.modules.catalog.router import router as catalog_router
from app.modules.catalog.service import batch_tracking_changing
from app.modules.customers.router import router as customers_router
from app.modules.employees.router import router as employees_router
from app.modules.expenses.router import router as expenses_router
from app.modules.insights.router import router as insights_router
from app.modules.inventory.router import router as inventory_router
from app.modules.inventory.service import refuse_tracking_change_with_stock
from app.modules.members.router import router as members_router
from app.modules.members.service import set_up_owner
from app.modules.organizations.router import router as organizations_router
from app.modules.organizations.service import organization_created
from app.modules.payments.router import router as payments_router
from app.modules.pharmacy import service as pharmacy
from app.modules.pharmacy.router import router as pharmacy_router
from app.modules.purchasing.router import router as purchasing_router
from app.modules.reporting.router import router as reporting_router
from app.modules.sales import service as sales
from app.modules.sales.router import router as sales_router
from app.modules.sync.router import router as sync_router
from app.modules.taxes.router import router as taxes_router
from app.modules.taxes.service import seed_tax_codes

ROUTERS: list[APIRouter] = [
    authentication_router,
    organizations_router,
    members_router,
    audit_router,
    taxes_router,
    accounting_router,
    # Before the catalogue, so /products/import is not read as a product ID.
    inventory_router,
    catalog_router,
    customers_router,
    payments_router,
    sales_router,
    purchasing_router,
    expenses_router,
    employees_router,
    reporting_router,
    pharmacy_router,
    insights_router,
    analyst_router,
    sync_router,
]


def register_hooks() -> None:
    organization_created.register(set_up_owner)
    organization_created.register(seed_accounts)
    organization_created.register(seed_tax_codes)
    batch_tracking_changing.register(refuse_tracking_change_with_stock)
    organization_created.register(pharmacy.seed_classes)
    sales.sale_checking.register(pharmacy.check_sale)
    sales.sale_completed.register(pharmacy.record_sale)
    sales.sale_returned.register(pharmacy.record_return)
