"""Record IDs. UUID version 7 sorts by creation time, which keeps indexes compact."""

import secrets
import threading
import time
import uuid
from datetime import datetime

_lock = threading.Lock()
_last = 0


def new_id() -> uuid.UUID:
    """IDs made by one process always increase, even within the same millisecond.

    Lists and queued work sort by ID, so records saved together keep their order.
    """
    global _last
    fresh = ((time.time_ns() // 1_000_000) << 74) | secrets.randbits(73)
    with _lock:
        # A small random step keeps IDs hard to guess.
        _last = fresh if fresh > _last else _last + 1 + secrets.randbits(32)
        value = _last
    # The 74 free bits sit around the fixed version (7) and variant (2) markers.
    milliseconds, free = value >> 74, value & ((1 << 74) - 1)
    high, low = free >> 62, free & ((1 << 62) - 1)
    return uuid.UUID(int=(milliseconds << 80) | (0x7 << 76) | (high << 64) | (0x2 << 62) | low)


def first_id_at(moment: datetime) -> uuid.UUID:
    """The smallest ID a record made at this moment can have. Finds recent records by ID."""
    milliseconds = int(moment.timestamp() * 1000)
    return uuid.UUID(int=(milliseconds << 80) | (0x7 << 76) | (0x2 << 62))
