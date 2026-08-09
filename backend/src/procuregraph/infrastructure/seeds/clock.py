"""Wall-clock adapter used by bootstrap and application composition."""

from datetime import UTC, datetime


class SystemClock:
    """Return timezone-aware wall-clock instants."""

    def now(self) -> datetime:
        return datetime.now(tz=UTC)


__all__ = ["SystemClock"]
