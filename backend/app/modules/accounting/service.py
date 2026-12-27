"""The accounting engine. Every change in value goes through ``post``."""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.context import Context
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.money import ZERO
from app.modules.accounting.chart import STARTING_ACCOUNTS
from app.modules.accounting.models import Account, AccountingLock, JournalEntry, JournalLine
from app.modules.accounting.schemas import (
    AccountCreate,
    AccountOutput,
    AccountUpdate,
    JournalEntryOutput,
    LockInput,
    ManualEntry,
    StatementLine,
)
from app.modules.audit.service import record
from app.modules.organizations.models import Organization
from app.modules.organizations.service import apply_changes, get_branch
from app.modules.platform.service import next_number


@dataclass(frozen=True)
class Line:
    """One side of an entry. ``account`` is a key from ``chart.py`` or an account ID."""

    account: str | uuid.UUID
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    memo: str | None = None
    customer_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None


def debit(
    account: str | uuid.UUID,
    amount: Decimal,
    memo: str | None = None,
    *,
    customer_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> Line:
    """A negative amount becomes a credit, so corrections need no special cases."""
    return Line(account, max(amount, ZERO), max(-amount, ZERO), memo, customer_id, supplier_id)


def credit(
    account: str | uuid.UUID,
    amount: Decimal,
    memo: str | None = None,
    *,
    customer_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> Line:
    return debit(account, -amount, memo, customer_id=customer_id, supplier_id=supplier_id)


def seed_accounts(db: Session, organization: Organization, _user_id: uuid.UUID) -> None:
    db.add_all(
        Account(
            organization_id=organization.id,
            code=item.code,
            name=item.name,
            type=item.type,
            system_key=item.key,
            is_control=item.is_control,
            is_long_term=item.is_long_term,
        )
        for item in STARTING_ACCOUNTS
    )
    db.flush()


def closed_through(ctx: Context) -> date | None:
    return ctx.db.scalar(
        select(AccountingLock.closed_through).where(
            AccountingLock.organization_id == ctx.organization_id
        )
    )


def _hold_books(ctx: Context, *, exclusive: bool = False) -> None:
    """Stops the books being closed while an entry is being posted, and the reverse."""
    function = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    ctx.db.execute(
        text(f"SELECT {function}(hashtextextended(:key, 0))"),
        {"key": f"books:{ctx.organization_id}"},
    )


def post(
    ctx: Context,
    *,
    source_type: str,
    source_id: uuid.UUID,
    description: str,
    lines: Sequence[Line],
    occurred_at: datetime | None = None,
    branch_id: uuid.UUID | None = None,
    reference: str | None = None,
    entry_date: date | None = None,
) -> uuid.UUID | None:
    """Record a balanced entry. Returns None when there is no value to record.

    With no ``entry_date``, the entry falls on the business's local date of ``occurred_at``. If
    that date is already closed it goes to the first open day, and ``occurred_at`` keeps the truth.
    """
    lines = [line for line in lines if line.debit or line.credit]
    if not lines:
        return None
    difference = sum((line.debit - line.credit for line in lines), ZERO)
    if difference:
        raise RuntimeError(f"Unbalanced {source_type} entry: off by {difference}")
    _hold_books(ctx)
    occurred_at = occurred_at or datetime.now(UTC)
    closed = closed_through(ctx)
    if entry_date is None:
        entry_date = occurred_at.astimezone(ctx.timezone).date()
        if closed and entry_date <= closed:
            entry_date = closed + timedelta(days=1)
    elif closed and entry_date <= closed:
        raise RuleViolation(f"The books are closed up to {closed}.", code="period_closed")
    accounts = _resolve(ctx, {line.account for line in lines})
    entry = JournalEntry(
        id=new_id(),
        organization_id=ctx.organization_id,
        entry_date=entry_date,
        occurred_at=occurred_at,
        branch_id=branch_id,
        source_type=source_type,
        source_id=source_id,
        reference=reference,
        description=description[:500],
        created_by=ctx.user_id,
    )
    ctx.db.add(entry)
    ctx.db.flush()
    ctx.db.add_all(
        JournalLine(
            organization_id=ctx.organization_id,
            entry_id=entry.id,
            account_id=accounts[line.account],
            debit=line.debit,
            credit=line.credit,
            memo=line.memo,
            customer_id=line.customer_id,
            supplier_id=line.supplier_id,
        )
        for line in lines
    )
    ctx.db.flush()
    return entry.id


def _resolve(ctx: Context, wanted: set[str | uuid.UUID]) -> dict[str | uuid.UUID, uuid.UUID]:
    keys = [item for item in wanted if isinstance(item, str)]
    found: dict[str | uuid.UUID, uuid.UUID] = {
        item: item for item in wanted if isinstance(item, uuid.UUID)
    }
    rows = ctx.db.execute(
        select(Account.system_key, Account.id).where(
            Account.organization_id == ctx.organization_id, Account.system_key.in_(keys)
        )
    )
    found.update({key: account_id for key, account_id in rows if key})
    missing = wanted - found.keys()
    if missing:
        raise RuntimeError(f"Missing accounts: {missing}")
    return found


def list_accounts(ctx: Context) -> list[Account]:
    return list(
        ctx.db.scalars(
            select(Account)
            .where(Account.organization_id == ctx.organization_id)
            .order_by(Account.code)
        )
    )


def get_account(ctx: Context, account_id: uuid.UUID) -> Account:
    account = ctx.db.scalar(
        select(Account).where(
            Account.organization_id == ctx.organization_id, Account.id == account_id
        )
    )
    if account is None:
        raise NotFound("Account not found.")
    return account


def create_account(ctx: Context, data: AccountCreate) -> Account:
    taken = ctx.db.scalar(
        select(Account.id).where(
            Account.organization_id == ctx.organization_id, Account.code == data.code
        )
    )
    if taken:
        raise Conflict("Another account already uses this code.", code="code_taken")
    account = Account(organization_id=ctx.organization_id, **data.model_dump())
    ctx.db.add(account)
    ctx.db.flush()
    record(ctx, "account.created", "account", account.id, code=account.code, name=account.name)
    return account


def update_account(ctx: Context, account_id: uuid.UUID, data: AccountUpdate) -> Account:
    account = get_account(ctx, account_id)
    if data.is_active is False and account.system_key:
        raise RuleViolation("The system posts to this account, so it must stay open.")
    changed = apply_changes(account, data.model_dump(exclude_unset=True))
    if changed:
        record(ctx, "account.updated", "account", account.id, changes=changed)
    return account


def check_open_accounts(ctx: Context, account_ids: set[uuid.UUID]) -> dict[uuid.UUID, Account]:
    """Accounts a person may post to by hand."""
    accounts = {
        account.id: account
        for account in ctx.db.scalars(
            select(Account).where(
                Account.organization_id == ctx.organization_id, Account.id.in_(account_ids)
            )
        )
    }
    if len(accounts) != len(account_ids):
        raise NotFound("Account not found.")
    for account in accounts.values():
        if account.is_control:
            raise RuleViolation(
                f"“{account.name}” follows detailed records and cannot be changed by hand.",
                code="control_account",
            )
        if not account.is_active:
            raise RuleViolation(f"“{account.name}” is closed.", code="account_closed")
    return accounts


def post_manual(ctx: Context, data: ManualEntry) -> JournalEntryOutput:
    if data.branch_id:
        get_branch(ctx, data.branch_id)
    check_open_accounts(ctx, {line.account_id for line in data.lines})
    if sum((line.debit - line.credit for line in data.lines), ZERO):
        raise RuleViolation("Debits and credits must be equal.", code="unbalanced")
    source_id = new_id()
    reference = next_number(ctx, "journal", "JE")
    entry_id = post(
        ctx,
        source_type="manual",
        source_id=source_id,
        description=data.description,
        branch_id=data.branch_id,
        reference=reference,
        entry_date=data.entry_date,
        lines=[Line(line.account_id, line.debit, line.credit, line.memo) for line in data.lines],
    )
    record(ctx, "journal.posted", "journal_entry", entry_id, reference=reference)
    return get_entry(ctx, entry_id)


def get_entry(ctx: Context, entry_id: uuid.UUID | None) -> JournalEntryOutput:
    entry = ctx.db.scalar(
        select(JournalEntry)
        .where(JournalEntry.organization_id == ctx.organization_id, JournalEntry.id == entry_id)
        .options(selectinload(JournalEntry.lines))
    )
    if entry is None:
        raise NotFound("Entry not found.")
    return _describe(ctx, [entry])[0]


def reverse_entry(ctx: Context, entry_id: uuid.UUID, reason: str) -> JournalEntryOutput:
    """Undo a manual entry by posting its mirror image. Other entries are undone at the source."""
    entry = get_entry(ctx, entry_id)
    if entry.source_type != "manual":
        raise RuleViolation(
            "This entry came from another record. Correct that record instead.",
            code="reverse_at_source",
        )
    if entry.reversed:
        raise Conflict("This entry was already reversed.", code="already_reversed")
    reversal_id = post(
        ctx,
        source_type="reversal",
        source_id=entry.id,
        description=f"Reversal: {reason}",
        branch_id=entry.branch_id,
        reference=entry.reference,
        lines=[Line(line.account_id, line.credit, line.debit) for line in entry.lines],
    )
    record(ctx, "journal.reversed", "journal_entry", entry.id, reason=reason)
    return get_entry(ctx, reversal_id)


def cancel_source(
    ctx: Context, source_type: str, source_id: uuid.UUID, description: str
) -> uuid.UUID | None:
    """Undo the entry of a cancelled record by posting its mirror image."""
    entry = ctx.db.scalar(
        select(JournalEntry).where(
            JournalEntry.organization_id == ctx.organization_id,
            JournalEntry.source_type == source_type,
            JournalEntry.source_id == source_id,
        )
    )
    if entry is None:
        return None
    lines = ctx.db.scalars(
        select(JournalLine).where(
            JournalLine.organization_id == ctx.organization_id, JournalLine.entry_id == entry.id
        )
    )
    return post(
        ctx,
        source_type=f"{source_type}_cancelled",
        source_id=source_id,
        description=description,
        branch_id=entry.branch_id,
        reference=entry.reference,
        lines=[
            Line(
                line.account_id,
                line.credit,
                line.debit,
                customer_id=line.customer_id,
                supplier_id=line.supplier_id,
            )
            for line in lines
        ],
    )


def list_entries(
    ctx: Context,
    *,
    limit: int,
    cursor: uuid.UUID | None,
    since: date | None,
    until: date | None,
    account_id: uuid.UUID | None,
) -> list[JournalEntryOutput]:
    query = select(JournalEntry).where(JournalEntry.organization_id == ctx.organization_id)
    if cursor:
        query = query.where(JournalEntry.id < cursor)
    if since:
        query = query.where(JournalEntry.entry_date >= since)
    if until:
        query = query.where(JournalEntry.entry_date <= until)
    if account_id:
        query = query.where(
            select(JournalLine.id)
            .where(
                JournalLine.organization_id == ctx.organization_id,
                JournalLine.entry_id == JournalEntry.id,
                JournalLine.account_id == account_id,
            )
            .exists()
        )
    query = query.order_by(JournalEntry.id.desc()).limit(limit)
    return _describe(ctx, list(ctx.db.scalars(query.options(selectinload(JournalEntry.lines)))))


def _describe(ctx: Context, entries: list[JournalEntry]) -> list[JournalEntryOutput]:
    reversed_ids = set(
        ctx.db.scalars(
            select(JournalEntry.source_id).where(
                JournalEntry.organization_id == ctx.organization_id,
                JournalEntry.source_type == "reversal",
                JournalEntry.source_id.in_([entry.id for entry in entries]),
            )
        )
    )
    return [
        JournalEntryOutput.model_validate(entry).model_copy(
            update={"reversed": entry.id in reversed_ids}
        )
        for entry in entries
    ]


def set_lock(ctx: Context, data: LockInput) -> date | None:
    """Close the books up to a date. An earlier date, or none, opens them again."""
    today = datetime.now(ctx.timezone).date()
    if data.closed_through and data.closed_through >= today:
        raise RuleViolation("Only past days can be closed.", code="future_close")
    _hold_books(ctx, exclusive=True)
    lock = ctx.db.scalar(
        select(AccountingLock).where(AccountingLock.organization_id == ctx.organization_id)
    )
    before = lock.closed_through if lock else None
    if data.closed_through is None:
        if lock:
            ctx.db.delete(lock)
    elif lock:
        lock.closed_through = data.closed_through
    else:
        ctx.db.add(
            AccountingLock(organization_id=ctx.organization_id, closed_through=data.closed_through)
        )
    record(ctx, "books.closed", "organization", None, before=before, after=data.closed_through)
    ctx.db.flush()
    return data.closed_through


def balances(
    ctx: Context,
    *,
    since: date | None = None,
    until: date | None = None,
    branch_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, tuple[Decimal, Decimal]]:
    """Total debits and credits of each account between two dates, inclusive."""
    query = (
        select(JournalLine.account_id, func.sum(JournalLine.debit), func.sum(JournalLine.credit))
        .join(
            JournalEntry,
            (JournalEntry.organization_id == JournalLine.organization_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(JournalLine.organization_id == ctx.organization_id)
        .group_by(JournalLine.account_id)
    )
    if since:
        query = query.where(JournalEntry.entry_date >= since)
    if until:
        query = query.where(JournalEntry.entry_date <= until)
    if branch_id:
        query = query.where(JournalEntry.branch_id == branch_id)
    return {account_id: (dr, cr) for account_id, dr, cr in ctx.db.execute(query)}


def balance_of(
    ctx: Context, key: str, *, since: date | None = None, until: date | None = None
) -> Decimal:
    """Debits minus credits of one system account."""
    account_id = _resolve(ctx, {key})[key]
    dr, cr = balances(ctx, since=since, until=until).get(account_id, (ZERO, ZERO))
    return dr - cr


Party = Literal["customer", "supplier"]


def _owed(party: Party) -> tuple[Any, Any]:
    """The column naming the party, and what one line adds to the amount owed."""
    if party == "customer":
        return JournalLine.customer_id, JournalLine.debit - JournalLine.credit
    return JournalLine.supplier_id, JournalLine.credit - JournalLine.debit


def owed_by_party(
    ctx: Context, party: Party, ids: Iterable[uuid.UUID] | None = None
) -> dict[uuid.UUID, Decimal]:
    """What customers owe, or suppliers are owed. Taken from the accounts, so they never differ."""
    column, amount = _owed(party)
    query = select(column, func.sum(amount)).where(
        JournalLine.organization_id == ctx.organization_id, column.is_not(None)
    )
    if ids is None:
        return dict(list(ctx.db.execute(query.group_by(column))))
    wanted = list(ids)
    found: dict[uuid.UUID, Decimal] = dict(
        list(ctx.db.execute(query.where(column.in_(wanted)).group_by(column)))
    )
    return {item: found.get(item, ZERO) for item in wanted}


def party_statement(
    ctx: Context, party: Party, party_id: uuid.UUID, *, cursor: uuid.UUID | None, limit: int
) -> list[StatementLine]:
    column, amount = _owed(party)
    query = (
        select(JournalLine.id, amount, JournalEntry)
        .join(
            JournalEntry,
            (JournalEntry.organization_id == JournalLine.organization_id)
            & (JournalEntry.id == JournalLine.entry_id),
        )
        .where(JournalLine.organization_id == ctx.organization_id, column == party_id)
    )
    if cursor:
        query = query.where(JournalLine.id < cursor)
    return [
        StatementLine(
            id=line_id,
            entry_date=entry.entry_date,
            occurred_at=entry.occurred_at,
            description=entry.description,
            reference=entry.reference,
            amount=value,
        )
        for line_id, value, entry in ctx.db.execute(
            query.order_by(JournalLine.id.desc()).limit(limit)
        )
    ]


def account_outputs(ctx: Context) -> list[AccountOutput]:
    return [AccountOutput.model_validate(item) for item in list_accounts(ctx)]
