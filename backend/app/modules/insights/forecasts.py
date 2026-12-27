"""Makes, stores and scores forecasts. The slow part runs outside any database transaction."""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import numpy as np
import structlog
from sqlalchemy import delete

from app.core.context import Context
from app.core.money import currency_decimals
from app.modules.insights import repository
from app.modules.insights.forecasting import MODEL_VERSION, Flags, Forecast, Numbers, forecast
from app.modules.insights.models import ForecastRun
from app.modules.insights.schemas import DayForecast, ForecastOutput, ForecastRecord, Forecasts
from app.modules.inventory import ledger
from app.modules.reporting.repository import Scope

log = structlog.get_logger(__name__)

MONEY_HORIZONS = (7, 28, 84)
DEMAND_HORIZONS = (7, 28)
# The busiest items per business. The rest use their plain average, and the screen says so.
MAX_ITEMS = 500
DEMAND_EVERY_DAYS = 7
HISTORY_DAYS = 365 * 2
KEEP_DEMAND_DAYS = 90
RECORD_DAYS = 180
MIN_COMPARED = 5
ZERO_TIME = time(0)


@dataclass
class Series:
    subject: str
    branch_id: uuid.UUID | None
    variant_id: uuid.UUID | None
    start: date
    values: Numbers
    known: Flags


@dataclass
class Work:
    """Everything read from the database for one refresh."""

    until: date
    decimals: int
    series: list[Series] = field(default_factory=list)


def _span(first: date, until: date) -> tuple[date, int]:
    start = max(first, until - timedelta(days=HISTORY_DAYS - 1))
    return start, (until - start).days + 1


def _series(
    subject: str,
    found: dict[date, float],
    until: date,
    branch_id: uuid.UUID | None = None,
    variant_id: uuid.UUID | None = None,
    first: date | None = None,
) -> Series:
    start, days = _span(first or min(found, default=until), until)
    values = np.array([found.get(start + timedelta(days=day), 0.0) for day in range(days)])
    return Series(subject, branch_id, variant_id, start, values, np.ones(days, dtype=np.bool_))


def collect(ctx: Context) -> Work:
    """Read the history up to yesterday. Today is not finished, so it is never used."""
    until = ledger.today(ctx) - timedelta(days=1)
    work = Work(until, currency_decimals(ctx.currency))
    scope = _history(ctx, until)
    by_branch: dict[uuid.UUID, dict[date, float]] = defaultdict(dict)
    everything: dict[date, float] = defaultdict(float)
    for day, branch_id, net, _ in repository.daily_sales(ctx.db, scope, ctx.timezone.key):
        by_branch[branch_id][day] = float(net)
        everything[day] += float(net)
    work.series.append(_series("sales", everything, until))
    if len(by_branch) > 1:
        work.series += [
            _series("sales", found, until, branch_id) for branch_id, found in by_branch.items()
        ]
    cash = {
        day: float(change)
        for day, change in repository.daily_cash(ctx.db, ctx.organization_id)
        if day <= until
    }
    work.series.append(_series("cash", cash, until))
    if _demand_is_due(ctx, until):
        work.series += _demand(ctx, scope, until)
    return work


def _history(ctx: Context, until: date) -> Scope:
    return Scope(
        ctx.organization_id,
        None,
        datetime.combine(until - timedelta(days=HISTORY_DAYS - 1), ZERO_TIME, ctx.timezone),
        datetime.combine(until + timedelta(days=1), ZERO_TIME, ctx.timezone),
    )


def _demand_is_due(ctx: Context, until: date) -> bool:
    runs = repository.latest_runs(
        ctx.db,
        ctx.organization_id,
        ["demand"],
        since=until - timedelta(days=DEMAND_EVERY_DAYS - 1),
    )
    return not runs


def _demand(ctx: Context, scope: Scope, until: date) -> list[Series]:
    zone = ctx.timezone.key
    sold: dict[tuple[uuid.UUID, uuid.UUID], dict[date, float]] = defaultdict(dict)
    for day, branch_id, variant_id, quantity in repository.daily_demand(ctx.db, scope, zone):
        # A return on a day without sales is not negative demand.
        sold[branch_id, variant_id][day] = max(float(quantity), 0.0)
    items = repository.items(ctx.db, ctx.organization_id)
    recent = until - timedelta(days=90)
    busiest = sorted(
        (key for key in sold if items[key[1]][2]),
        key=lambda key: sum(value > 0 for day, value in sold[key].items() if day > recent),
        reverse=True,
    )
    if len(busiest) > MAX_ITEMS:
        log.info("demand_forecasts_limited", items=len(busiest), forecast=MAX_ITEMS)
        busiest = busiest[:MAX_ITEMS]
    moved: dict[tuple[uuid.UUID, uuid.UUID], dict[date, float]] = defaultdict(dict)
    wanted = set(busiest)
    for day, branch_id, variant_id, quantity in repository.daily_stock_change(
        ctx.db, ctx.organization_id, zone
    ):
        if (branch_id, variant_id) in wanted:
            moved[branch_id, variant_id][day] = float(quantity)
    result = []
    for key in busiest:
        series = _series("demand", sold[key], until, *key)
        level = sum(change for day, change in moved[key].items() if day < series.start)
        for position in range(len(series.values)):
            opening = level
            level += moved[key].get(series.start + timedelta(days=position), 0.0)
            # Nothing on the shelf all day and nothing sold: demand that day is unknown.
            if opening <= 0 and level <= 0 and series.values[position] == 0:
                series.known[position] = False
        result.append(series)
    return result


def predict(work: Work) -> list[ForecastRun]:
    """The slow calculation. It touches no database."""
    runs = []
    for series in work.series:
        is_demand = series.subject == "demand"
        results = forecast(
            series.values,
            DEMAND_HORIZONS if is_demand else MONEY_HORIZONS,
            known=series.known,
            intermittent=is_demand,
            can_be_negative=series.subject == "cash",
        )
        for horizon, result in results.items():
            run = ForecastRun(
                subject=series.subject,
                branch_id=series.branch_id,
                variant_id=series.variant_id,
                horizon=horizon,
                data_from=series.start,
                data_until=work.until,
                status="insufficient",
                model_version=MODEL_VERSION,
            )
            if isinstance(result, str):
                run.reason = result
            else:
                _fill(run, result, 3 if is_demand else work.decimals)
            runs.append(run)
    return runs


def _fill(run: ForecastRun, result: Forecast, decimals: int) -> None:
    lowest = -np.inf if run.subject == "cash" else 0.0

    def exact(value: float) -> Decimal:
        return Decimal(str(round(max(value, lowest), decimals)))

    total = float(result.values.sum())
    run.status, run.model, run.is_simple = "ready", result.model, result.is_simple
    run.total = exact(total)
    run.low, run.high = exact(total - result.total_reach), exact(total + result.total_reach)
    run.checks = result.checks
    run.error = _ratio(result.error)
    run.simple_error = _ratio(result.simple_error)
    if run.subject != "demand":
        run.days = [
            [
                (run.data_until + timedelta(days=day)).isoformat(),
                *(
                    str(exact(value + reach))
                    for reach in (0, -result.daily_reach, result.daily_reach)
                ),
            ]
            for day, value in enumerate(result.values.tolist(), start=1)
        ]


def _ratio(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(round(min(value, 99), 4)))


def save(ctx: Context, runs: list[ForecastRun], work: Work) -> None:
    _score(ctx, work)
    for run in runs:
        run.organization_id = ctx.organization_id
        ctx.db.add(run)
    ctx.db.execute(
        delete(ForecastRun).where(
            ForecastRun.organization_id == ctx.organization_id,
            ForecastRun.subject == "demand",
            ForecastRun.data_until < work.until - timedelta(days=KEEP_DEMAND_DAYS),
        )
    )


def _score(ctx: Context, work: Work) -> None:
    """Compare finished forecasts with what really happened."""
    series = {(item.subject, item.branch_id, item.variant_id): item for item in work.series}
    for run in repository.finished_unscored(ctx.db, ctx.organization_id, work.until):
        item = series.get((run.subject, run.branch_id, run.variant_id))
        if item is None:
            continue
        first = (run.data_until - item.start).days + 1
        window = slice(first, first + run.horizon)
        run.scored_at = datetime.now(UTC)
        # Demand cannot be compared fairly when the shelf was empty.
        if first >= 0 and item.known[window].all():
            run.actual = Decimal(str(round(float(item.values[window].sum()), 4)))


def list_forecasts(ctx: Context) -> list[ForecastOutput]:
    runs = [
        run
        for run in repository.latest_runs(ctx.db, ctx.organization_id, ["sales", "cash"])
        if ctx.branch_ids is None or run.branch_id in ctx.branch_ids
    ]
    return [
        ForecastOutput(
            subject=run.subject,
            branch_id=run.branch_id,
            horizon=run.horizon,
            made_at=run.created_at,
            data_from=run.data_from,
            data_until=run.data_until,
            reason=run.reason,
            total=run.total,
            low=run.low,
            high=run.high,
            days=[
                DayForecast(day=date.fromisoformat(day), value=value, low=low, high=high)
                for day, value, low, high in run.days or []
            ],
            model=run.model,
            model_version=run.model_version,
            is_simple=run.is_simple,
            checks=run.checks,
            error=run.error,
            simple_error=run.simple_error,
        )
        for run in runs
    ]


def track_record(ctx: Context) -> list[ForecastRecord]:
    """How earlier forecasts turned out. Overlapping ones are skipped, as they are not
    independent evidence."""
    since = ledger.today(ctx) - timedelta(days=RECORD_DAYS)
    groups: dict[tuple[str, uuid.UUID | None, int], list[ForecastRun]] = defaultdict(list)
    for run in repository.scored_runs(ctx.db, ctx.organization_id, since):
        if ctx.branch_ids is not None and run.branch_id not in ctx.branch_ids:
            continue
        chosen = groups[run.subject, run.branch_id, run.horizon]
        if not chosen or (chosen[-1].data_until - run.data_until).days >= run.horizon:
            chosen.append(run)
    records = []
    for (subject, branch_id, horizon), runs in groups.items():
        inside, errors = 0, []
        for run in runs:
            if run.actual is None or run.low is None or run.high is None or run.total is None:
                continue
            inside += run.low <= run.actual <= run.high
            if run.actual > 0 and subject != "cash":
                errors.append(abs(run.actual - run.total) / run.actual)
        share = Decimal(inside) / len(runs)
        records.append(
            ForecastRecord(
                subject=subject,
                branch_id=branch_id,
                horizon=horizon,
                compared=len(runs),
                inside_range=share.quantize(Decimal("0.0001")),
                average_error=(sum(errors, Decimal(0)) / len(errors)).quantize(Decimal("0.0001"))
                if errors
                else None,
                # Four in five should be inside. Half or fewer means the pattern has changed.
                is_drifting=len(runs) >= MIN_COMPARED and share <= Decimal("0.5"),
            )
        )
    return records


def overview(ctx: Context, is_refreshing: bool) -> Forecasts:
    forecasts = list_forecasts(ctx)
    return Forecasts(
        refreshed_at=max((item.made_at for item in forecasts), default=None),
        is_refreshing=is_refreshing,
        forecasts=forecasts,
        record=track_record(ctx),
    )
