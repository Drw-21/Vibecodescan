"""Every permission in the system, and the default role that holds each one."""

from enum import StrEnum


class Permission(StrEnum):
    ORGANIZATION_MANAGE = "organization.manage"
    MEMBERS_MANAGE = "members.manage"
    DEVICES_MANAGE = "devices.manage"
    AUDIT_VIEW = "audit.view"
    PRODUCTS_VIEW = "products.view"
    PRODUCTS_MANAGE = "products.manage"
    COSTS_VIEW = "costs.view"
    STOCK_VIEW = "stock.view"
    STOCK_ADJUST = "stock.adjust"
    STOCK_APPROVE = "stock.approve"
    STOCK_TRANSFER = "stock.transfer"
    SALES_CREATE = "sales.create"
    SALES_VIEW = "sales.view"
    SALES_REFUND = "sales.refund"
    SALES_OVERRIDE = "sales.override"
    SHIFTS_MANAGE = "shifts.manage"
    CUSTOMERS_VIEW = "customers.view"
    CUSTOMERS_MANAGE = "customers.manage"
    CUSTOMERS_ERASE = "customers.erase"
    PURCHASING_VIEW = "purchasing.view"
    PURCHASING_MANAGE = "purchasing.manage"
    PURCHASING_RECEIVE = "purchasing.receive"
    PURCHASING_PAY = "purchasing.pay"
    ACCOUNTING_VIEW = "accounting.view"
    ACCOUNTING_POST = "accounting.post"
    ACCOUNTING_CLOSE = "accounting.close"
    EXPENSES_CREATE = "expenses.create"
    EXPENSES_APPROVE = "expenses.approve"
    EMPLOYEES_VIEW = "employees.view"
    EMPLOYEES_MANAGE = "employees.manage"
    REPORTS_VIEW = "reports.view"
    INSIGHTS_VIEW = "insights.view"
    ANALYST_ASK = "analyst.ask"
    PHARMACY_VIEW = "pharmacy.view"
    PHARMACY_MANAGE = "pharmacy.manage"
    PHARMACY_APPROVE = "pharmacy.approve"


P = Permission
_PHARMACIST_ONLY = {P.PHARMACY_VIEW, P.PHARMACY_APPROVE}

DEFAULT_ROLES: dict[str, frozenset[Permission]] = {
    "Owner": frozenset(set(Permission) - _PHARMACIST_ONLY),
    "Manager": frozenset(
        {
            P.DEVICES_MANAGE,
            P.PRODUCTS_VIEW,
            P.PRODUCTS_MANAGE,
            P.COSTS_VIEW,
            P.STOCK_VIEW,
            P.STOCK_ADJUST,
            P.STOCK_APPROVE,
            P.STOCK_TRANSFER,
            P.SALES_CREATE,
            P.SALES_VIEW,
            P.SALES_REFUND,
            P.SALES_OVERRIDE,
            P.SHIFTS_MANAGE,
            P.CUSTOMERS_VIEW,
            P.CUSTOMERS_MANAGE,
            P.PURCHASING_VIEW,
            P.PURCHASING_MANAGE,
            P.PURCHASING_RECEIVE,
            P.EXPENSES_CREATE,
            P.EXPENSES_APPROVE,
            P.EMPLOYEES_VIEW,
            P.EMPLOYEES_MANAGE,
            P.REPORTS_VIEW,
            P.INSIGHTS_VIEW,
            P.ANALYST_ASK,
            P.PHARMACY_MANAGE,
        }
    ),
    "Cashier": frozenset(
        {
            P.PRODUCTS_VIEW,
            P.STOCK_VIEW,
            P.SALES_CREATE,
            P.CUSTOMERS_VIEW,
            P.CUSTOMERS_MANAGE,
        }
    ),
    "Storekeeper": frozenset(
        {
            P.PRODUCTS_VIEW,
            P.STOCK_VIEW,
            P.STOCK_ADJUST,
            P.STOCK_TRANSFER,
            P.PURCHASING_VIEW,
            P.PURCHASING_RECEIVE,
            # Can record an expense, which then waits for approval.
            P.EXPENSES_CREATE,
        }
    ),
    "Accountant": frozenset(
        {
            P.PRODUCTS_VIEW,
            P.COSTS_VIEW,
            P.STOCK_VIEW,
            P.SALES_VIEW,
            P.CUSTOMERS_VIEW,
            P.PURCHASING_VIEW,
            P.PURCHASING_PAY,
            P.ACCOUNTING_VIEW,
            P.ACCOUNTING_POST,
            P.ACCOUNTING_CLOSE,
            P.EXPENSES_CREATE,
            P.EXPENSES_APPROVE,
            P.REPORTS_VIEW,
            P.INSIGHTS_VIEW,
            P.ANALYST_ASK,
        }
    ),
    "Pharmacist": frozenset(
        {
            P.PRODUCTS_VIEW,
            P.STOCK_VIEW,
            P.STOCK_ADJUST,
            P.SALES_CREATE,
            P.CUSTOMERS_VIEW,
            P.CUSTOMERS_MANAGE,
            P.PURCHASING_VIEW,
            P.PURCHASING_RECEIVE,
            P.PHARMACY_VIEW,
            P.PHARMACY_MANAGE,
            P.PHARMACY_APPROVE,
        }
    ),
}
OWNER_ROLE = "Owner"
