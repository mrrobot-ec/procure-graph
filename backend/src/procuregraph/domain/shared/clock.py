"""Clock protocol: the injected source of time (datetime.now in domain code is banned)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Provides the current timezone-aware instant; injected, never called ad hoc."""

    def now(self) -> datetime:
        """Return the current instant as a timezone-aware datetime."""
        ...


def elapsed_ms(clock: Clock, started: datetime) -> int:
    """Whole milliseconds since `started`, measured on the injected clock.

    Latency is observed by the caller, never read off a reply: a provider that
    reports its own latency is reporting a claim, not a measurement. Clamped at
    zero so a clock that steps backwards cannot produce a negative duration.
    """
    return max(int((clock.now() - started).total_seconds() * 1000), 0)
