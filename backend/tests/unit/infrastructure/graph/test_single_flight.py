"""Single-flight: deterministic lock keys and refuse-when-held semantics."""

from procuregraph.infrastructure.graph.errors import MissionBusyError
from procuregraph.infrastructure.graph.single_flight import (
    SingleFlight,
    advisory_lock_key,
)
from tests.unit.infrastructure.graph.conftest import GRAPH_MISSION, MemoryLocks

_SIGNED_64 = 2**63


def test_lock_keys_are_deterministic_signed_bigints() -> None:
    key = advisory_lock_key(GRAPH_MISSION)
    assert key == advisory_lock_key(GRAPH_MISSION)
    assert -_SIGNED_64 <= key < _SIGNED_64
    assert key != advisory_lock_key("00000000-0000-0000-0000-00000000abc2")


def test_a_high_bit_uuid_folds_into_the_signed_range() -> None:
    key = advisory_lock_key("ffffffff-ffff-ffff-ffff-ffffffffffff")
    assert -_SIGNED_64 <= key < _SIGNED_64


async def test_the_guard_acquires_and_releases() -> None:
    locks = MemoryLocks()
    flight = SingleFlight(locks)
    async with flight.guard(GRAPH_MISSION) as acquired:
        assert acquired
        assert locks.held
    assert not locks.held


async def test_a_held_mission_is_refused() -> None:
    locks = MemoryLocks()
    flight = SingleFlight(locks)
    async with flight.guard(GRAPH_MISSION) as first:
        assert first
        async with flight.guard(GRAPH_MISSION) as second:
            assert second is False


def test_refuse_builds_the_typed_error() -> None:
    error = SingleFlight.refuse(GRAPH_MISSION)
    assert isinstance(error, MissionBusyError)
    assert error.mission_id == GRAPH_MISSION
