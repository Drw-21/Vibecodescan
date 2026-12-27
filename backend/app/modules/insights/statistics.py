"""Small statistical tests that separate real changes from everyday ups and downs."""

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass

# A value this many typical spreads away from the usual level counts as unusual (Iglewicz and
# Hoaglin's recommendation for the modified z-score).
UNUSUAL_SCORE = 3.5
MIN_HISTORY = 6
MAD_TO_SPREAD = 1.4826


@dataclass(frozen=True)
class Usual:
    """The usual range of a value, and how far a new value is from it."""

    middle: float
    low: float
    high: float
    score: float

    @property
    def is_unusual(self) -> bool:
        return abs(self.score) > UNUSUAL_SCORE


def compare_with_usual(value: float, history: Sequence[float]) -> Usual | None:
    """None when there is too little history, or the history never varied from zero."""
    if len(history) < MIN_HISTORY:
        return None
    middle = statistics.median(history)
    spread = MAD_TO_SPREAD * statistics.median(abs(item - middle) for item in history)
    if spread == 0:
        spread = statistics.stdev(history)
    # A shop that sells exactly the same every day should not raise an alarm over small change.
    spread = max(spread, abs(middle) * 0.05)
    if spread == 0:
        return None
    reach = UNUSUAL_SCORE * spread
    return Usual(middle, middle - reach, middle + reach, (value - middle) / spread)


@dataclass(frozen=True)
class Trend:
    # Chance of seeing a pattern this strong when nothing is really changing.
    p_value: float
    # Total change over the period as a share of the starting level. None when it started at zero.
    change: float | None


def trend_of(values: Sequence[float]) -> Trend:
    """Mann-Kendall test for a steady rise or fall, with the Theil-Sen slope for its size.

    Both ignore how the values are distributed and are hardly moved by a single odd week.
    """
    values = [float(value) for value in values]
    count = len(values)
    if count < 3:
        return Trend(1.0, None)
    signs = 0
    slopes = []
    for first in range(count - 1):
        for second in range(first + 1, count):
            difference = values[second] - values[first]
            signs += (difference > 0) - (difference < 0)
            slopes.append(difference / (second - first))
    ties: dict[float, int] = {}
    for value in values:
        ties[value] = ties.get(value, 0) + 1
    variance = count * (count - 1) * (2 * count + 5)
    variance -= sum(size * (size - 1) * (2 * size + 5) for size in ties.values())
    if variance <= 0 or signs == 0:
        return Trend(1.0, 0.0)
    score = (signs - math.copysign(1, signs)) / math.sqrt(variance / 18)
    p_value = math.erfc(abs(score) / math.sqrt(2))
    slope = statistics.median(slopes)
    start = statistics.median(value - slope * position for position, value in enumerate(values))
    return Trend(p_value, slope * (count - 1) / start if start > 0 else None)


def surviving(p_values: Sequence[float], false_share: float = 0.1) -> list[bool]:
    """Benjamini-Hochberg: which findings to keep when many things are tested at once.

    Testing 1,000 products at 5% would report about 50 trends that do not exist. This keeps the
    expected share of false findings below ``false_share``.
    """
    order = sorted(range(len(p_values)), key=lambda position: p_values[position])
    last = 0
    for rank, position in enumerate(order, start=1):
        if p_values[position] <= false_share * rank / len(p_values):
            last = rank
    kept = set(order[:last])
    return [position in kept for position in range(len(p_values))]
