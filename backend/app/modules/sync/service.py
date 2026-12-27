"""Selling without a connection.

There are no reservations: a till that is offline cannot know what other tills sell. It sells from
the last figures it had. When the connection is back, its sales are always accepted, because the
goods and the money have already changed hands. Whatever does not fit the records is listed for a
manager to settle.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.ids import first_id_at
from app.core.permissions import Permission
from app.modules.audit.service import record
from app.modules.catalog.repository import packs_for_tills
from app.modules.inventory import ledger
from app.modules.inventory.models import StockMovement
from app.modules.members import repository as members
from app.modules.organizations.service import get_organization
from app.modules.payments import service as payments
from app.modules.pharmacy.repository import restricted
from app.modules.platform.service import run_once
from app.modules.sales import service as sales
from app.modules.sales.models import Sale
from app.modules.sales.schemas import SaleCreate, SaleOutput
from app.modules.sales.service import Concern, OfflineSale
from app.modules.sync.models import SyncIssue
from app.modules.sync.schemas import (
    IssueOutput,
    IssueSettle,
    OfflineItem,
    OfflineItems,
    OfflineSaleInput,
    OfflineSaleResult,
)

# Longer than any change takes to be saved, so nothing is missed between two downloads.
OVERLAP = timedelta(minutes=2)
MAX_CLOCK_ERROR = timedelta(minutes=5)


def list_items(
    ctx: Context,
    branch_id: uuid.UUID,
    since: datetime | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> OfflineItems:
    ctx.require_branch(branch_id)
    as_of = datetime.now(UTC) - OVERLAP
    moved = select(StockMovement.variant_id).where(
        StockMovement.organization_id == ctx.organization_id,
        StockMovement.branch_id == branch_id,
        StockMovement.id >= first_id_at(since or as_of),
    )
    rows = packs_for_tills(
        ctx.db, ctx.organization_id, since=since, moved=moved, cursor=cursor, limit=limit + 1
    )
    more, rows = len(rows) > limit, rows[:limit]
    locked = (
        {
            variant_id
            for variant_id, rule in restricted(
                ctx.db, ctx.organization_id, {row.variant.id for row in rows}
            )
            if rule.needs_prescription or rule.needs_pharmacist
        }
        if get_organization(ctx).pharmacy_enabled
        else set()
    )
    return OfflineItems(
        items=[
            OfflineItem(
                **item.model_dump(),
                is_active=row.is_active,
                is_restricted=item.variant_id in locked,
            )
            for row, item in zip(rows, sales.till_items(ctx, branch_id, rows), strict=True)
        ],
        next_cursor=rows[-1].pack.id if more else None,
        as_of=as_of,
    )


def accept_sale(ctx: Context, key: str | None, data: OfflineSaleInput) -> OfflineSaleResult:
    seller = _seller(ctx, data.sold_by)
    concerns: list[Concern] = []

    def save() -> SaleOutput:
        shift = payments.shift_for_offline_sale(seller, data.shift_id)
        prefix = sales.receipt_prefix(seller, shift)
        if not data.number.startswith(f"{prefix}-OFF-"):
            raise RuleViolation("This receipt number belongs to another till.", code="wrong_number")
        now = datetime.now(UTC)
        occurred_at = data.occurred_at
        # A smaller difference is mostly the time it took to send, so the till's time is better.
        if abs(now - data.sent_at) > MAX_CLOCK_ERROR:
            occurred_at = now - (data.sent_at - data.occurred_at)
            concerns.append(Concern("clock", {"till_time": data.occurred_at.isoformat()}))
        occurred_at = min(max(occurred_at, shift.opened_at), now)
        limit = get_organization(ctx).offline_limit_hours
        if now - occurred_at > timedelta(hours=limit):
            concerns.append(Concern("late", {"limit_hours": limit}))
        offline = OfflineSale(
            number=data.number,
            occurred_at=occurred_at,
            tax_rates=[line.tax_rate for line in data.lines],
            tax_inclusive=data.tax_inclusive,
            concerns=concerns,
        )
        create = SaleCreate.model_validate(
            data.model_dump(include={"shift_id", "customer_id", "discount", "payments", "note"})
            | {"lines": [line.model_dump(exclude={"tax_rate"}) for line in data.lines]}
        )
        sale = sales.create_sale(seller, create, offline)
        ctx.db.add_all(
            SyncIssue(
                organization_id=ctx.organization_id,
                branch_id=sale.branch_id,
                sale_id=sale.id,
                kind=concern.kind,
                details=concern.details,
                status="open",
            )
            for concern in concerns
        )
        record(
            ctx, "sale.synced", "sale", sale.id,
            number=sale.number, sold_by=data.sold_by, sold_at=occurred_at,
            to_check=[concern.kind for concern in concerns],
        )  # fmt: skip
        return sale

    # The same operation and key as a sale made online. If that sale did reach the server before
    # the connection broke, it is found here instead of being made twice.
    sale = run_once(seller, "sale", key, data, SaleOutput, save, match_request=False)
    if sale.number != data.number:
        _note_already_saved(ctx, sale, data)
    return OfflineSaleResult(sale_id=sale.id, number=sale.number, issues=len(concerns))


def _note_already_saved(ctx: Context, sale: SaleOutput, data: OfflineSaleInput) -> None:
    """The first try did arrive. The cashier may have changed the basket before trying again."""
    known = select(SyncIssue.id).where(
        SyncIssue.organization_id == ctx.organization_id, SyncIssue.sale_id == sale.id
    )
    if ctx.db.scalar(known.limit(1)):
        return  # This is the same offline sale, sent once more.
    record(ctx, "sale.already_saved", "sale", sale.id, number=sale.number, printed=data.number)
    saved = sorted((line.pack_id, line.quantity) for line in sale.lines)
    sold = sorted((line.pack_id, line.quantity) for line in data.lines)
    tendered = {payment.method for payment in sale.payments}
    paid = sum((payment.amount for payment in data.payments), Decimal(0))
    if (
        saved != sold
        or tendered != {payment.method for payment in data.payments}
        or sale.discount != data.discount + sum((line.discount for line in data.lines), Decimal(0))
    ):
        details = {"saved": str(sale.total), "paid": str(paid), "printed": data.number}
        ctx.db.add(
            SyncIssue(
                organization_id=ctx.organization_id,
                branch_id=sale.branch_id,
                sale_id=sale.id,
                kind="changed",
                details=details,
                status="open",
            )
        )


def _seller(ctx: Context, user_id: uuid.UUID) -> Context:
    """Sales belong to whoever made them. Only a manager can send another person's."""
    if user_id == ctx.user_id:
        return ctx
    ctx.require(Permission.SALES_OVERRIDE)
    membership = members.membership_of(ctx.db, ctx.organization_id, user_id)
    if membership is None:
        raise NotFound("The person who made this sale was not found.")
    held = members.permissions_of(ctx.db, ctx.organization_id, membership.id)
    return replace(
        ctx,
        user_id=user_id,
        membership_id=membership.id,
        permissions=frozenset(Permission(item) for item in held if item in Permission),
    )


# ---- What a manager settles ----


def list_issues(
    ctx: Context, branch_id: uuid.UUID, status: str, cursor: uuid.UUID | None, limit: int
) -> list[IssueOutput]:
    ctx.require_branch(branch_id)
    query = (
        select(SyncIssue, Sale)
        .join(
            Sale,
            (Sale.organization_id == SyncIssue.organization_id) & (Sale.id == SyncIssue.sale_id),
        )
        .where(
            SyncIssue.organization_id == ctx.organization_id,
            SyncIssue.branch_id == branch_id,
            SyncIssue.status == status,
        )
    )
    if cursor:
        query = query.where(SyncIssue.id < cursor)
    rows = ctx.db.execute(query.order_by(SyncIssue.id.desc()).limit(limit))
    return [_describe(issue, sale) for issue, sale in rows]


def _describe(issue: SyncIssue, sale: Sale) -> IssueOutput:
    return IssueOutput(
        id=issue.id,
        branch_id=issue.branch_id,
        sale_id=issue.sale_id,
        sale_number=sale.number,
        sold_at=sale.occurred_at,
        kind=issue.kind,
        details=issue.details,
        status=issue.status,
        note=issue.note,
        settled_at=issue.settled_at,
    )


def settle_issue(ctx: Context, issue_id: uuid.UUID, data: IssueSettle) -> IssueOutput:
    issue = ctx.db.scalar(
        select(SyncIssue)
        .where(SyncIssue.organization_id == ctx.organization_id, SyncIssue.id == issue_id)
        .with_for_update()
    )
    if issue is None:
        raise NotFound("Not found.")
    ctx.require_branch(issue.branch_id)
    if issue.status != "open":
        raise Conflict("This was already settled.", code="already_settled")
    matched = None
    if data.batch_id:
        if issue.kind != "stock":
            raise RuleViolation("A batch is only for missing stock.")
        ctx.require(Permission.STOCK_APPROVE)
        matched = ledger.match_shortage(
            ctx, issue.branch_id, uuid.UUID(issue.details["variant_id"]), data.batch_id
        )
    issue.status, issue.note = "settled", data.note
    issue.settled_by, issue.settled_at = ctx.user_id, datetime.now(UTC)
    record(
        ctx, "sync_issue.settled", "sale", issue.sale_id,
        kind=issue.kind, note=data.note, batch_id=data.batch_id, matched=matched,
    )  # fmt: skip
    ctx.db.flush()
    return _describe(issue, ctx.db.get_one(Sale, issue.sale_id))
