"""Shared behavioral contract for deterministic and wall-clock implementations."""

from datetime import UTC, datetime
from typing import Protocol

import pytest

from procuregraph.infrastructure.seeds.clock import SystemClock
from tests.unit.application.fakes import FIXED_INSTANT, FixedClock


class Clock(Protocol):
    def now(self) -> datetime: ...


@pytest.fixture(params=(FixedClock, SystemClock), ids=("fixed", "system"))
def clock(request: pytest.FixtureRequest) -> Clock:
    return request.param()


def test_clock_returns_utc_aware_and_non_decreasing_instants(clock: Clock) -> None:
    first = clock.now()
    second = clock.now()

    assert first.tzinfo is UTC
    assert second >= first


def test_fixed_clock_retains_its_injected_instant() -> None:
    assert FixedClock().now() == FIXED_INSTANT
