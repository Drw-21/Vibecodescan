"""Checks that every figure in an answer was really looked up.

Telling an AI not to invent figures is not enough, so the answer is checked before anyone sees
it. A number passes only if a lookup returned it, allowing for rounding and percentages.
"""

import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATES = re.compile(
    rf"\d{{4}}-\d{{2}}-\d{{2}}"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?(?:\s*(?:-|–|to|and)\s*\d{{1,2}}(?:st|nd|rd|th)?)?"
    rf"\s+{MONTH}(?:,?\s+\d{{4}})?\b"
    rf"|\b{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*(?:-|–|to|and)\s*\d{{1,2}})?(?:,?\s+\d{{4}})?\b"
    rf"|\b{MONTH}\s+\d{{4}}\b",
    re.IGNORECASE,
)
LIST_MARKERS = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
NUMBER = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?"
    r"(?:\s*(%|per\s?cent\b|thousand\b|million\b|billion\b|bn\b|[kmb]\b))?",
    re.IGNORECASE,
)
SCALES = {"k": 3, "thousand": 3, "m": 6, "million": 6, "b": 9, "bn": 9, "billion": 9}


def numbers_in(value: Any) -> set[Decimal]:
    """Every number in looked-up data, plus the length of each list, as people count rows."""
    found: set[Decimal] = set()
    if isinstance(value, dict):
        for item in value.values():
            found |= numbers_in(item)
    elif isinstance(value, list):
        found.add(Decimal(len(value)))
        for item in value:
            found |= numbers_in(item)
    elif isinstance(value, bool) or value is None:
        pass
    elif isinstance(value, int | float):
        found.add(abs(Decimal(str(value))))
    elif isinstance(value, str):
        for whole, fraction, _ in NUMBER.findall(value):
            found.add(Decimal(whole.replace(",", "") + fraction))
    return found


def unsupported(answer: str, evidence: Iterable[Any]) -> list[str]:
    """The figures in ``answer`` that no lookup returned."""
    known: set[Decimal] = set()
    for item in evidence:
        known |= numbers_in(item)
    text = LIST_MARKERS.sub(" ", DATES.sub(" ", answer))
    missing = []
    for match in NUMBER.finditer(text):
        whole, fraction, suffix = match.groups()
        shown = Decimal(whole.replace(",", "") + (fraction or ""))
        places = Decimal(1).scaleb(-len((fraction or ".")[1:]))
        suffix = (suffix or "").lower().replace(" ", "")
        if suffix in {"%", "percent"}:
            # A share is stored as 0.125 and written as 12.5%.
            options = [value * 100 for value in known] + list(known)
        elif suffix in SCALES:
            options = [value.scaleb(-SCALES[suffix]) for value in known]
        else:
            options = list(known)
        if not any(option.quantize(places, ROUND_HALF_UP) == shown for option in options):
            missing.append(match.group().strip())
    return missing
