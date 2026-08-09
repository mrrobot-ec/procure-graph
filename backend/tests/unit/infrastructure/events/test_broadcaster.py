"""EventBroadcaster: exactly-once in-order delivery from wake-ups and poll recovery."""

import asyncio
from collections.abc import AsyncIterator, Callable

from procuregraph.infrastructure.events.broadcaster import EventBroadcaster
from procuregraph.infrastructure.events.hub import MissionEventHub, Subscription
from procuregraph.infrastructure.events.record import StoredEvent
from tests.unit.infrastructure.events.conftest import MISSION, stored_event

PRIVATE_TYPE = "internal.reconciliation_note"


class FakeSource:
    """In-memory events table + ledger heads for the broadcaster protocol."""

    def __init__(self, rows: list[StoredEvent]) -> None:
        self.rows = list(rows)

    def add(self, row: StoredEvent) -> None:
        self.rows.append(row)

    async def by_id(self, event_id: int) -> StoredEvent | None:
        matches = [row for row in self.rows if row.id == event_id]
        return matches[0] if matches else None

    async def for_mission(
        self, mission_id: str, after_seq: int, up_to_seq: int | None = None
    ) -> tuple[StoredEvent, ...]:
        selected = [
            row
            for row in self.rows
            if row.mission_id == mission_id
            and row.seq > after_seq
            and (up_to_seq is None or row.seq <= up_to_seq)
        ]
        return tuple(sorted(selected, key=lambda row: row.seq))

    async def heads(self) -> dict[str, int]:
        heads: dict[str, int] = {}
        for row in self.rows:
            heads[row.mission_id] = max(heads.get(row.mission_id, 0), row.seq)
        return heads


def silent_notifications() -> AsyncIterator[int]:
    async def source() -> AsyncIterator[int]:
        await asyncio.Event().wait()
        yield 0  # unreachable; the yield makes this an async generator

    return source()


def broadcaster(
    source: FakeSource,
    hub: MissionEventHub,
    notifications: Callable[[], AsyncIterator[int]] | None = None,
    poll_interval_seconds: float = 99.0,
) -> EventBroadcaster:
    return EventBroadcaster(
        source=source,
        hub=hub,
        notifications=notifications if notifications is not None else silent_notifications,
        poll_interval_seconds=poll_interval_seconds,
        retry_delay_seconds=0.01,
    )


async def collect(subscription: Subscription, count: int) -> list[int]:
    events = []
    for _ in range(count):
        events.append((await asyncio.wait_for(subscription.get(), timeout=2)).seq)
    return events


async def test_advance_delivers_public_rows_in_order_and_drops_private_types() -> None:
    source = FakeSource(
        [
            stored_event(seq=1),
            stored_event(seq=2, event_type=PRIVATE_TYPE),
            stored_event(seq=3),
        ]
    )
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    unit = broadcaster(source, hub)
    await unit.advance(MISSION, 3)
    assert await collect(subscription, 2) == [1, 3]
    assert subscription.queue.empty()


async def test_advance_is_exactly_once_per_seq() -> None:
    source = FakeSource([stored_event(seq=1)])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    unit = broadcaster(source, hub)
    await unit.advance(MISSION, 1)
    await unit.advance(MISSION, 1)
    await unit.advance(MISSION, 0)
    assert await collect(subscription, 1) == [1]
    assert subscription.queue.empty()


async def test_poll_once_delivers_everything_past_each_cursor() -> None:
    source = FakeSource([stored_event(seq=1), stored_event(seq=2)])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    unit = broadcaster(source, hub)
    await unit.poll_once()
    assert await collect(subscription, 2) == [1, 2]


async def test_start_baselines_committed_heads_so_history_is_replay_only() -> None:
    source = FakeSource([stored_event(seq=1), stored_event(seq=2)])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    unit = broadcaster(source, hub)
    await unit.start()
    try:
        await unit.poll_once()
        assert subscription.queue.empty()
        source.add(stored_event(seq=3))
        await unit.poll_once()
        assert await collect(subscription, 1) == [3]
    finally:
        await unit.stop()


async def test_a_single_notification_gap_fills_every_missed_row_in_order() -> None:
    source = FakeSource([])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    gate = asyncio.Event()

    async def gated() -> AsyncIterator[int]:
        await gate.wait()
        yield 3
        await asyncio.Event().wait()

    unit = broadcaster(source, hub, gated)
    await unit.start()
    try:
        for seq in (1, 2, 3):
            source.add(stored_event(seq=seq))
        gate.set()
        assert await collect(subscription, 3) == [1, 2, 3]
    finally:
        await unit.stop()


async def test_a_dead_listen_source_is_retried_and_flow_continues() -> None:
    source = FakeSource([])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    gate = asyncio.Event()
    calls = {"count": 0}

    async def flaky() -> AsyncIterator[int]:
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("listen connection lost")
        await gate.wait()
        yield 1
        await asyncio.Event().wait()

    unit = broadcaster(source, hub, flaky)
    await unit.start()
    try:
        source.add(stored_event(seq=1))
        gate.set()
        assert await collect(subscription, 1) == [1]
        assert calls["count"] == 2
    finally:
        await unit.stop()


async def test_an_exhausted_listen_stream_reconnects() -> None:
    source = FakeSource([])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    gate = asyncio.Event()
    calls = {"count": 0}

    async def ending() -> AsyncIterator[int]:
        calls["count"] += 1
        if calls["count"] == 1:
            return  # a gracefully-closed stream: ends without yielding
        await gate.wait()
        yield 1
        await asyncio.Event().wait()

    unit = broadcaster(source, hub, ending)
    await unit.start()
    try:
        source.add(stored_event(seq=1))
        gate.set()
        assert await collect(subscription, 1) == [1]
        assert calls["count"] == 2
    finally:
        await unit.stop()


async def test_a_notification_for_an_uncommitted_id_is_ignored() -> None:
    source = FakeSource([])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    gate = asyncio.Event()

    async def gated() -> AsyncIterator[int]:
        await gate.wait()
        yield 404
        yield 1
        await asyncio.Event().wait()

    unit = broadcaster(source, hub, gated)
    await unit.start()
    try:
        source.add(stored_event(seq=1))
        gate.set()
        assert await collect(subscription, 1) == [1]
        assert subscription.queue.empty()
    finally:
        await unit.stop()


async def test_the_poll_loop_recovers_missed_events_without_notifications() -> None:
    source = FakeSource([])
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION)
    unit = broadcaster(source, hub, poll_interval_seconds=0.01)
    await unit.start()
    try:
        source.add(stored_event(seq=1))
        assert await collect(subscription, 1) == [1]
    finally:
        await unit.stop()
