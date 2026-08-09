"""Seed-runtime adapters: pinned ids, tz-aware clock, silent publisher."""

from datetime import UTC
from uuid import UUID

from procuregraph.infrastructure.seeds.clock import SystemClock
from procuregraph.infrastructure.seeds.fixed_id import FixedId
from procuregraph.infrastructure.seeds.null_publisher import NullEventPublisher


def test_the_system_clock_is_timezone_aware() -> None:
    assert SystemClock().now().tzinfo is UTC


def test_a_fixed_id_yields_the_same_pinned_uuid_forever() -> None:
    generator = FixedId(UUID(int=0xD310))
    assert generator.new_id() == UUID(int=0xD310)
    assert generator.new_id() == UUID(int=0xD310)


async def test_the_null_publisher_swallows_events() -> None:
    await NullEventPublisher().publish(())
