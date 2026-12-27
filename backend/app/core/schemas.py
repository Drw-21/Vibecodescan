from pydantic import BaseModel, ConfigDict


class Input(BaseModel):
    """Data sent by a client. Unknown fields are refused rather than silently ignored."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[Item](Output):
    """One page of a list. Pass ``next_cursor`` back to get the next page."""

    items: list[Item]
    next_cursor: str | None = None
