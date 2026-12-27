"""Forecasts of a daily series, always tested on days the model has not seen.

How a forecast is made:

1. Every candidate forecasts several past periods using only the days before each period.
2. A model is used only if it beats the best simple method by a clear margin there.
3. The choice is then tested once more on the most recent period, which played no part in it.
4. The likely range comes from the real errors of steps 1 and 3, not from the model's own claim.

Without enough history there is no forecast, only the reason why.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import version
from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray

log = structlog.get_logger(__name__)

WEEK = 7
MIN_TRAINING_DAYS = 42
MIN_CHECKS = 4
MAX_CHECKS = 8
MIN_ACTIVE_DAYS = 14
# A model must be at least this much better than the best simple method.
REQUIRED_GAIN = 0.05
RANGE = 0.8
# Raise the first number whenever this file changes the results.
MODEL_VERSION = f"1/statsforecast-{version('statsforecast')}"

Numbers = NDArray[np.float64]
Flags = NDArray[np.bool_]


@dataclass(frozen=True)
class Forecast:
    horizon: int
    model: str
    is_simple: bool
    values: Numbers
    # Half the width of the likely range of a single day, and of the whole period.
    daily_reach: float
    total_reach: float
    checks: int
    # Average daily miss as a share of sales, on the most recent unseen period.
    error: float | None
    simple_error: float | None


def days_needed(horizon: int) -> int:
    return MIN_TRAINING_DAYS + (MIN_CHECKS - 1) * WEEK + 2 * horizon


def _candidates(intermittent: bool) -> tuple[dict[str, Any], dict[str, Any]]:
    # Loading this library takes seconds, and only the background worker needs it.
    from statsforecast import models

    simple = {
        "same_day_last_week": models.SeasonalNaive(season_length=WEEK),
        "four_week_average": models.WindowAverage(window_size=4 * WEEK),
        "weekday_average": models.SeasonalWindowAverage(season_length=WEEK, window_size=4),
    }
    advanced: dict[str, Any] = {
        "theta": models.DynamicOptimizedTheta(season_length=WEEK),
        "smoothing": models.SimpleExponentialSmoothingOptimized(),
    }
    if intermittent:
        advanced["croston"] = models.CrostonSBA()
    else:
        advanced["ets"] = models.AutoETS(season_length=WEEK)
    return simple, advanced


def fill_unknown(values: Numbers, known: Flags) -> Numbers:
    """Replace days without a fair measurement, using earlier days only.

    A day with an empty shelf says nothing about demand. Counting it as zero would make the
    system order too little of exactly the items that sell out.
    """
    filled = values.copy()
    for day in np.flatnonzero(~known).tolist():
        same_weekday = [
            values[earlier]
            for earlier in range(day - WEEK, max(-1, day - 8 * WEEK - 1), -WEEK)
            if known[earlier]
        ][:4]
        recent = values[max(0, day - 4 * WEEK) : day][known[max(0, day - 4 * WEEK) : day]]
        if same_weekday:
            filled[day] = float(np.mean(same_weekday))
        else:
            filled[day] = float(recent.mean()) if recent.size else 0.0
    return filled


def _predict(name: str, model: Any, history: Numbers, horizon: int) -> Numbers | None:
    try:
        result = np.asarray(model.forecast(y=history, h=horizon)["mean"], dtype=np.float64)
    except Exception:
        # A model that cannot handle a series is left out. The simple methods always work.
        log.warning("forecast_model_failed", model=name, days=len(history), exc_info=True)
        return None
    return result if np.isfinite(result).all() else None


def forecast(
    values: Numbers,
    horizons: tuple[int, ...],
    *,
    known: Flags | None = None,
    intermittent: bool = False,
    can_be_negative: bool = False,
) -> dict[int, Forecast | str]:
    """A forecast, or the reason there is none, for each number of days ahead."""
    days = len(values)
    known = np.ones(days, dtype=np.bool_) if known is None else known
    results: dict[int, Forecast | str] = {}
    active = int(np.count_nonzero(values[known]))
    for horizon in horizons:
        if days < days_needed(horizon):
            results[horizon] = (
                f"Needs {days_needed(horizon)} days of history. There are {days} so far."
            )
        elif active < MIN_ACTIVE_DAYS:
            results[horizon] = (
                f"Needs activity on at least {MIN_ACTIVE_DAYS} days. There are {active}."
            )
    ready = [horizon for horizon in horizons if horizon not in results]
    if not ready:
        return results

    filled = fill_unknown(values, known)
    simple, advanced = _candidates(intermittent)
    everything = simple | advanced
    cache: dict[tuple[str, int], Numbers | None] = {}
    longest: dict[int, int] = {}
    plan = {horizon: _check_points(days, horizon) for horizon in ready}
    for horizon, starts in plan.items():
        for start in starts:
            longest[start] = max(longest.get(start, 0), horizon)
    longest[days] = max(ready)

    def predicted(name: str, start: int, horizon: int) -> Numbers | None:
        if (name, start) not in cache:
            made = _predict(name, everything[name], filled[:start], longest[start])
            if made is not None and not can_be_negative:
                made = np.maximum(made, 0)
            cache[name, start] = made
        found = cache[name, start]
        return None if found is None else found[:horizon]

    for horizon, starts in plan.items():
        results[horizon] = _choose(
            values, known, horizon, starts, list(simple), list(everything), predicted
        )
    return results


def _check_points(days: int, horizon: int) -> list[int]:
    """Where each tested period starts. The first is the final test; the others choose a model.

    The choosing periods all end before the final test begins.
    """
    latest = days - 2 * horizon
    earlier = [latest - WEEK * step for step in range(MAX_CHECKS)]
    return [days - horizon, *(start for start in earlier if start >= MIN_TRAINING_DAYS)]


def _choose(
    values: Numbers,
    known: Flags,
    horizon: int,
    starts: list[int],
    simple: list[str],
    names: list[str],
    predicted: Callable[[str, int, int], Numbers | None],
) -> Forecast | str:
    def misses(name: str, start: int) -> Numbers | None:
        """Actual less forecast, with days that had no fair measurement left empty."""
        made = predicted(name, start, horizon)
        if made is None:
            return None
        window = slice(start, start + horizon)
        if not known[window].any():
            return None
        return np.where(known[window], values[window] - made, np.nan)

    test, *choosing = [start for start in starts if known[start : start + horizon].any()]
    if not choosing:
        return "The item was out of stock too often to judge its demand."
    scores: dict[str, float] = {}
    for name in names:
        errors = [misses(name, start) for start in choosing]
        complete: list[Numbers] = [error for error in errors if error is not None]
        if len(complete) == len(choosing) and predicted(name, len(values), horizon) is not None:
            scores[name] = float(sum(float(np.nansum(np.abs(error))) for error in complete))
    best_simple = min((name for name in simple if name in scores), key=scores.__getitem__)
    best = min(scores, key=scores.__getitem__)
    if scores[best] > (1 - REQUIRED_GAIN) * scores[best_simple]:
        best = best_simple

    window = slice(test, test + horizon)
    actual = float(np.abs(values[window][known[window]]).sum())

    def share(name: str) -> float | None:
        error = misses(name, test)
        return float(np.nansum(np.abs(error))) / actual if error is not None and actual else None

    tested = [error for start in starts if (error := misses(best, start)) is not None]
    made = predicted(best, len(values), horizon)
    if made is None or not tested:
        return "No method could forecast this history."
    return Forecast(
        horizon=horizon,
        model=best,
        is_simple=best in simple,
        values=made,
        daily_reach=_reach(np.concatenate(tested), len(tested)),
        total_reach=_reach(
            np.array([np.nanmean(error) * horizon for error in tested]), len(tested)
        ),
        checks=len(tested),
        error=share(best),
        simple_error=share(best_simple),
    )


def _reach(errors: Numbers, checks: int) -> float:
    """Wide enough to hold about 80% of outcomes, and wider still when few checks were made."""
    from scipy.stats import t

    typical = math.sqrt(float(np.nanmean(errors**2)))
    return typical * float(t.ppf((1 + RANGE) / 2, df=checks)) * math.sqrt(1 + 1 / checks)
