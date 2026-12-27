"""Finds figures outside their usual range and keeps the records behind them.

An unusual figure is a question, not an accusation. A person looks at it and says what it was.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.dialects.postgresql import insert

from app.core.context import Context
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.schemas import Page
from app.modules.audit.service import record
from app.modules.insights import repository
from app.modules.insights.models import Anomaly
from app.modules.insights.schemas import AnomalyOutput, AnomalyReview
from app.modules.insights.statistics import Usual, compare_with_usual
from app.modules.organizations.service import list_branches
from app.modules.reporting.repository import Scope
from app.modules.reporting.service import visible_branches

# How many finished days are checked each night, in case a night was missed.
CHECK_DAYS = 3
SAME_WEEKDAYS = 8
HISTORY_DAYS = 365
RECORDS = 20
# Many products are checked at once, so each must stand out more.
PRODUCT_SCORE = 6
MIN_PRICE_CHANGE = 0.15
STEP = Decimal("0.0001")


def _record(kind: str, record_id: uuid.UUID, label: str, amount: Decimal) -> dict[str, Any]:
    return {"type": kind, "id": str(record_id), "label": label, "amount": str(amount)}


class Finder:
    """One nightly check of one organization."""

    def __init__(self, ctx: Context, today: date) -> None:
        self.ctx = ctx
        self.today = today
        self.days = [today - timedelta(days=back) for back in range(CHECK_DAYS, 0, -1)]
        self.branches = {branch.id: branch.name for branch in list_branches(ctx)}
        self.found: list[dict[str, Any]] = []

    def run(self) -> int:
        self._sales_and_returns()
        self._expenses()
        self._stock_losses()
        self._demand()
        self._supplier_prices()
        if not self.found:
            return 0
        saved = self.ctx.db.execute(
            insert(Anomaly)
            .values(self.found)
            .on_conflict_do_nothing(index_elements=["organization_id", "key"])
            .returning(Anomaly.id)
        )
        return len(saved.all())

    def _scope(self, start: date, days: int, branch_id: uuid.UUID | None) -> Scope:
        def midnight(day: date) -> datetime:
            return datetime.combine(day, time(0), self.ctx.timezone)

        return Scope(
            self.ctx.organization_id,
            None if branch_id is None else [branch_id],
            midnight(start),
            midnight(start + timedelta(days=days)),
        )

    def _add(
        self,
        kind: str,
        key: str,
        day: date,
        title: str,
        value: float,
        usual: Usual,
        records: Iterable[dict[str, Any]],
        *,
        branch_id: uuid.UUID | None,
        measure: str = "money",
    ) -> None:
        def exact(number: float) -> Decimal:
            return Decimal(str(number)).quantize(STEP)

        self.found.append(
            {
                "id": new_id(),
                "organization_id": self.ctx.organization_id,
                "key": f"{kind}:{key}",
                "kind": kind,
                "branch_id": branch_id,
                "happened_on": day,
                "title": title[:300],
                "measure": measure,
                "value": exact(value),
                "usual": exact(usual.middle),
                "usual_low": exact(max(usual.low, 0)),
                "usual_high": exact(usual.high),
                "records": list(records)[:RECORDS],
            }
        )

    def _sales_and_returns(self) -> None:
        zone = self.ctx.timezone.key
        window = self._scope(self.today - timedelta(days=70), 70, None)
        daily: dict[uuid.UUID, dict[date, float]] = defaultdict(dict)
        for day, branch_id, net, _ in repository.daily_sales(self.ctx.db, window, zone):
            daily[branch_id][day] = float(net)
        returned: dict[uuid.UUID, dict[date, float]] = defaultdict(lambda: defaultdict(float))
        returns = repository.returns_in(self.ctx.db, window)
        for item, _ in returns:
            day = item.occurred_at.astimezone(self.ctx.timezone).date()
            returned[item.branch_id][day] += float(item.total)

        weekly: dict[uuid.UUID, list[float]] = {}
        monday = self.today - timedelta(days=self.today.weekday())
        for branch_id, sales in daily.items():
            name, opened = self.branches[branch_id], min(sales)
            for day in self.days:
                before = [day - timedelta(weeks=back) for back in range(1, SAME_WEEKDAYS + 1)]
                history = [sales.get(earlier, 0.0) for earlier in before if earlier >= opened]
                value = sales.get(day, 0.0)
                usual = compare_with_usual(value, history)
                if usual and usual.is_unusual:
                    word = "high" if value > usual.middle else "low"
                    largest = repository.sales_on(
                        self.ctx.db, self._scope(day, 1, branch_id), RECORDS
                    )
                    self._add(
                        "sales",
                        f"{branch_id}:{day}",
                        day,
                        f"Unusually {word} sales at {name}",
                        value,
                        usual,
                        [_record("sale", sale.id, sale.number, sale.total) for sale in largest],
                        branch_id=branch_id,
                    )
                self._check_returns(branch_id, name, opened, day, returned[branch_id], returns)
            weeks = [monday - timedelta(weeks=back) for back in range(1, SAME_WEEKDAYS + 2)]
            if opened <= weeks[-1]:
                weekly[branch_id] = [
                    sum(sales.get(week + timedelta(days=day), 0.0) for day in range(7))
                    for week in weeks
                ]
        if len(weekly) > 1:
            self._branch_shares(weekly, monday - timedelta(weeks=1))

    def _check_returns(
        self,
        branch_id: uuid.UUID,
        name: str,
        opened: date,
        day: date,
        returned: dict[date, float],
        returns: list[Any],
    ) -> None:
        value = returned.get(day, 0.0)
        span = min((day - opened).days, 60)
        history = [returned.get(day - timedelta(days=back), 0.0) for back in range(1, span + 1)]
        usual = compare_with_usual(value, history)
        if usual is None or not usual.is_unusual or value < usual.middle:
            return
        records = [
            _record("sale", item.sale_id, f"{item.number} for {number}", item.total)
            for item, number in returns
            if item.branch_id == branch_id
            and item.occurred_at.astimezone(self.ctx.timezone).date() == day
        ]
        self._add(
            "returns",
            f"{branch_id}:{day}",
            day,
            f"Unusually many refunds at {name}",
            value,
            usual,
            records,
            branch_id=branch_id,
        )

    def _branch_shares(self, weekly: dict[uuid.UUID, list[float]], week: date) -> None:
        totals = [sum(weeks) for weeks in zip(*weekly.values(), strict=True)]
        if min(totals) <= 0:
            return
        for branch_id, weeks in weekly.items():
            shares = [value / total for value, total in zip(weeks, totals, strict=True)]
            usual = compare_with_usual(shares[0], shares[1:])
            if usual and usual.is_unusual:
                word = "larger" if shares[0] > usual.middle else "smaller"
                self._add(
                    "branch",
                    f"{branch_id}:{week}",
                    week,
                    f"{self.branches[branch_id]} made a {word} part of sales than usual",
                    shares[0],
                    usual,
                    [],
                    branch_id=branch_id,
                    measure="share",
                )

    def _expenses(self) -> None:
        since = self.today - timedelta(days=HISTORY_DAYS)
        earlier: dict[uuid.UUID, list[float]] = defaultdict(list)
        rows = repository.approved_expenses(self.ctx.db, self.ctx.organization_id, since)
        for expense, category in rows:
            value = float(expense.net)
            usual = compare_with_usual(value, earlier[expense.account_id])
            earlier[expense.account_id].append(value)
            # Approval may come days after the money was spent.
            decided = expense.decided_at or expense.created_at
            is_recent = decided.astimezone(self.ctx.timezone).date() >= self.days[0]
            if is_recent and usual and usual.is_unusual and value > usual.middle:
                self._add(
                    "expense",
                    str(expense.id),
                    expense.spent_on,
                    f"Unusually large expense under {category}",
                    value,
                    usual,
                    [
                        _record(
                            "expense",
                            expense.id,
                            f"{expense.number}, {expense.description}",
                            expense.net,
                        )
                    ],
                    branch_id=expense.branch_id,
                )

    def _stock_losses(self) -> None:
        start = datetime.combine(
            self.today - timedelta(days=HISTORY_DAYS), time(0), self.ctx.timezone
        )
        earlier: dict[uuid.UUID, list[float]] = defaultdict(list)
        for source_id, branch_id, moment, value, variants in repository.stock_losses(
            self.ctx.db, self.ctx.organization_id, start
        ):
            usual = compare_with_usual(float(value), earlier[branch_id])
            earlier[branch_id].append(float(value))
            day = moment.astimezone(self.ctx.timezone).date()
            if day in self.days and usual and usual.is_unusual and value > usual.middle:
                self._add(
                    "stock_loss",
                    str(source_id),
                    day,
                    f"Unusually large stock loss at {self.branches[branch_id]}",
                    float(value),
                    usual,
                    [
                        _record(
                            "stock_adjustment", source_id, f"{len(variants)} items removed", value
                        )
                    ],
                    branch_id=branch_id,
                )

    def _demand(self) -> None:
        """The last full week of each product against the eight weeks before it."""
        monday = self.today - timedelta(days=self.today.weekday())
        weeks = [monday - timedelta(weeks=back) for back in range(1, SAME_WEEKDAYS + 2)]
        window = self._scope(weeks[-1], 7 * len(weeks), None)
        weekly: dict[uuid.UUID, dict[date, float]] = defaultdict(dict)
        for week, variant_id, quantity in repository.weekly_products(
            self.ctx.db, window, self.ctx.timezone.key
        ):
            weekly[variant_id][week] = float(quantity)
        items = repository.items(self.ctx.db, self.ctx.organization_id)
        sold = repository.first_and_last_sales(self.ctx.db, self.ctx.organization_id, None)
        for variant_id, found in weekly.items():
            if sold[variant_id][0].astimezone(self.ctx.timezone).date() > weeks[-1]:
                continue
            latest, *history = [found.get(week, 0.0) for week in weeks]
            usual = compare_with_usual(latest, history)
            if usual is None or abs(usual.score) < PRODUCT_SCORE:
                continue
            word = "high" if latest > usual.middle else "low"
            self._add(
                "demand",
                f"{variant_id}:{weeks[0]}",
                weeks[0],
                f"Unusually {word} demand for {items[variant_id][0]}",
                latest,
                usual,
                [],
                branch_id=None,
                measure="quantity",
            )

    def _supplier_prices(self) -> None:
        start = datetime.combine(
            self.today - timedelta(days=HISTORY_DAYS), time(0), self.ctx.timezone
        )
        earlier: dict[uuid.UUID, list[tuple[float, dict[str, Any]]]] = defaultdict(list)
        for row in repository.supplier_costs(self.ctx.db, self.ctx.organization_id, start):
            variant_id, label, receipt_id, number, branch_id, moment, cost, supplier = row
            before = earlier[variant_id]
            usual = compare_with_usual(float(cost), [price for price, _ in before])
            here = _record("delivery", receipt_id, f"{number} from {supplier}", cost)
            before.append((float(cost), here))
            day = moment.astimezone(self.ctx.timezone).date()
            if day not in self.days or usual is None or not usual.is_unusual:
                continue
            if abs(float(cost) - usual.middle) < MIN_PRICE_CHANGE * usual.middle:
                continue
            word = "high" if float(cost) > usual.middle else "low"
            self._add(
                "supplier_price",
                f"{receipt_id}:{variant_id}",
                day,
                f"Unusually {word} price for {label} from {supplier}",
                float(cost),
                usual,
                [item for _, item in reversed(before)],
                branch_id=branch_id,
            )


def list_anomalies(
    ctx: Context,
    branch_id: uuid.UUID | None,
    status: str | None,
    cursor: uuid.UUID | None,
    limit: int,
) -> Page[AnomalyOutput]:
    rows = repository.anomalies(
        ctx.db,
        ctx.organization_id,
        visible_branches(ctx, branch_id),
        status=status,
        cursor=cursor,
        limit=limit + 1,
    )
    return Page[AnomalyOutput].of(rows, limit)


def review(ctx: Context, anomaly_id: uuid.UUID, data: AnomalyReview) -> AnomalyOutput:
    anomaly = ctx.db.get(Anomaly, anomaly_id, with_for_update=True)
    if anomaly is None or anomaly.organization_id != ctx.organization_id:
        raise NotFound("Not found.")
    if anomaly.branch_id:
        ctx.require_branch(anomaly.branch_id)
    elif ctx.branch_ids is not None:
        raise NotFound("Not found.")
    if anomaly.status != "open":
        raise Conflict("Someone has already reviewed this.", code="already_reviewed")
    anomaly.status, anomaly.note = data.status, data.note
    anomaly.reviewed_by, anomaly.reviewed_at = ctx.user_id, datetime.now(UTC)
    record(ctx, "anomaly.reviewed", "anomaly", anomaly.id, after=data.model_dump())
    return AnomalyOutput.model_validate(anomaly)
