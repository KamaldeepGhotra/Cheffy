"""Hourly limits, counted in memory. The app runs as one process, and losing the counts on a
restart does no harm."""

from collections import deque
from threading import Lock
from time import monotonic as now

from fastapi import HTTPException

HOUR = 3600

_uses: dict[str, deque[float]] = {}
_lock = Lock()


def reset() -> None:
    _uses.clear()


def spend(uses: list[tuple[str, int]], message: str) -> None:
    """Count one use of each key, or refuse with 429 and count nothing if any is at its limit."""
    with _lock:
        started = now()
        for key in list(_uses):
            while _uses[key] and _uses[key][0] <= started - HOUR:
                _uses[key].popleft()
            if not _uses[key]:
                del _uses[key]
        if any(len(_uses.get(key, ())) >= limit for key, limit in uses):
            raise HTTPException(status_code=429, detail=message)
        for key, _ in uses:
            _uses.setdefault(key, deque()).append(started)
