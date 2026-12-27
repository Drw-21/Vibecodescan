from collections.abc import Sequence
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    """Data sent by a client. Unknown fields are refused rather than silently ignored."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Decision(Input):
    approve: bool


class Reason(Input):
    reason: str = Field(min_length=3, max_length=500)


class Page[Item](Output):
    """One page of a list. Pass ``next_cursor`` back to get the next page."""

    items: list[Item]
    next_cursor: str | None = None

    @classmethod
    def of(cls, rows: Sequence[Any], limit: int) -> Self:
        """Build a page from up to ``limit + 1`` rows. The extra row shows that more exist."""
        more = len(rows) > limit
        return cls(items=list(rows[:limit]), next_cursor=str(rows[limit - 1].id) if more else None)
