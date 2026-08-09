"""Clock protocol is satisfied by any object exposing a tz-aware now()."""

from datetime import UTC, datetime

from procuregraph.domain.shared.clock import Clock

FIXED_INSTANT = datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)


class FixedClock:
    def now(self) -> datetime:
        return FIXED_INSTANT


def test_a_fixed_clock_satisfies_the_protocol() -> None:
    clock: Clock = FixedClock()
    assert clock.now() == FIXED_INSTANT
    assert clock.now().tzinfo is UTC
