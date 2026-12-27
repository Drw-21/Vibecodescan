"""Sales and returns as one list of figures, for reports. Returns count as negative sales."""

import uuid
from typing import Any

from sqlalchemy import literal, select, union_all
from sqlalchemy.sql.selectable import Subquery

from app.modules.sales.models import Sale, SaleLine, SaleReturn, SaleReturnLine


def sale_facts(organization_id: uuid.UUID) -> Subquery:
    """One row for each sale and each return."""
    sold = select(
        Sale.id.label("sale_id"),
        Sale.occurred_at,
        Sale.branch_id,
        Sale.customer_id,
        Sale.created_by,
        Sale.net,
        Sale.tax,
        Sale.total,
        Sale.cost,
        Sale.discount,
        literal(1).label("sales"),
        literal(0).label("returns"),
    ).where(Sale.organization_id == organization_id)
    returned = (
        select(
            SaleReturn.sale_id,
            SaleReturn.occurred_at,
            SaleReturn.branch_id,
            Sale.customer_id,
            SaleReturn.created_by,
            -SaleReturn.net,
            -SaleReturn.tax,
            -SaleReturn.total,
            -SaleReturn.cost,
            literal(0),
            literal(0),
            literal(1),
        )
        .join(
            Sale,
            (Sale.organization_id == SaleReturn.organization_id) & (Sale.id == SaleReturn.sale_id),
        )
        .where(SaleReturn.organization_id == organization_id)
    )
    return union_all(sold, returned).subquery("sale_facts")


def line_facts(organization_id: uuid.UUID) -> Subquery:
    """One row for each item sold and each item returned. Quantity is in the smallest unit."""
    sold = (
        select(
            SaleLine.sale_id,
            SaleLine.variant_id,
            SaleLine.tax_code_id,
            SaleLine.tax_rate,
            Sale.occurred_at,
            Sale.branch_id,
            SaleLine.units.label("quantity"),
            SaleLine.net,
            SaleLine.tax,
            SaleLine.cost,
        )
        .join(
            Sale, (Sale.organization_id == SaleLine.organization_id) & (Sale.id == SaleLine.sale_id)
        )
        .where(SaleLine.organization_id == organization_id)
    )
    part: Any = SaleReturnLine.quantity * SaleLine.units / SaleLine.quantity
    returned = (
        select(
            SaleLine.sale_id,
            SaleLine.variant_id,
            SaleLine.tax_code_id,
            SaleLine.tax_rate,
            SaleReturn.occurred_at,
            SaleReturn.branch_id,
            -part,
            -SaleReturnLine.net,
            -SaleReturnLine.tax,
            -SaleReturnLine.cost,
        )
        .join(
            SaleReturn,
            (SaleReturn.organization_id == SaleReturnLine.organization_id)
            & (SaleReturn.id == SaleReturnLine.return_id),
        )
        .join(
            SaleLine,
            (SaleLine.organization_id == SaleReturnLine.organization_id)
            & (SaleLine.id == SaleReturnLine.sale_line_id),
        )
        .where(SaleReturnLine.organization_id == organization_id)
    )
    return union_all(sold, returned).subquery("line_facts")
