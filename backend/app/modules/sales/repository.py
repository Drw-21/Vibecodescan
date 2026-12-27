import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.catalog.repository import contains
from app.modules.customers.models import Customer
from app.modules.sales.models import Sale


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
