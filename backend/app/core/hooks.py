"""Extension points. Lower layers call hooks; higher layers register for them.

This is how the shared modules stay unaware of the industry add-ons built on top of them.
Registration happens once, in ``app/bootstrap.py``.
"""

from collections.abc import Callable
from typing import Any


class Hook[**Params]:
    def __init__(self, name: str) -> None:
        self.name = name
        self._handlers: list[Callable[Params, Any]] = []

    def register(self, handler: Callable[Params, Any]) -> None:
        if handler not in self._handlers:
            self._handlers.append(handler)

    def __call__(self, *args: Params.args, **kwargs: Params.kwargs) -> None:
        for handler in self._handlers:
            handler(*args, **kwargs)
