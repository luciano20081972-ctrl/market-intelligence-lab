from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Lock

from packages.core.time import utc_now


class InProcessRateLimiter:
    """Single-instance fixed-window limiter; not shared across multiple processes."""

    def __init__(self, limit: int = 10, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window = timedelta(seconds=window_seconds)
        self._events: dict[str, deque[datetime]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, *, now: datetime | None = None) -> bool:
        current = now or datetime.now(UTC)
        with self._lock:
            events = self._events[key]
            cutoff = current - self.window
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                return False
            events.append(current)
            return True


def retry_after_seconds(value: str | None) -> float | None:
    """Read the provider's delay or HTTP date without scheduling a retry."""
    if not value:
        return None
    value = value.strip()
    try:
        if value.isascii() and value.isdigit():
            return float(int(value))
        deadline = parsedate_to_datetime(value)
        if deadline.tzinfo is not None:
            return max(0.0, (deadline - utc_now()).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return None
    return None
