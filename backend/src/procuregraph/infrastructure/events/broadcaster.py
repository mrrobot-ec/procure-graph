"""EventBroadcaster: LISTEN wake-ups + ledger_heads short-poll, fanned out via the hub.

NOTIFY is a wake-up only (design/02 §8): the payload carries the event id, the
broadcaster reads the row. The periodic poll of committed ledger heads is the
missed-notification recovery — kill the LISTEN connection and events still flow.
Per-mission cursors deliver every public event exactly once, in seq order,
gap-filling from the table whenever a wake-up skips ahead.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

import structlog

from procuregraph.infrastructure.events.projections import project

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Mapping

    from procuregraph.infrastructure.events.hub import MissionEventHub
    from procuregraph.infrastructure.events.record import StoredEvent

_logger = structlog.get_logger()


class BroadcastSource(Protocol):
    """What the broadcaster reads: single rows, seq ranges, and committed heads."""

    async def by_id(self, event_id: int) -> StoredEvent | None:
        """Fetch one committed row by its NOTIFY payload id."""
        ...

    async def for_mission(
        self, mission_id: str, after_seq: int, up_to_seq: int | None = None
    ) -> tuple[StoredEvent, ...]:
        """Fetch a mission's rows after a seq (optionally bounded), in seq order."""
        ...

    async def heads(self) -> Mapping[str, int]:
        """Snapshot committed ledger heads: mission id → last committed seq."""
        ...


@dataclass
class EventBroadcaster:
    """One LISTEN feed plus a recovery poll, delivering exactly once per mission seq."""

    source: BroadcastSource
    hub: MissionEventHub
    notifications: Callable[[], AsyncIterator[int]]
    poll_interval_seconds: float
    retry_delay_seconds: float = 1.0
    _cursors: dict[str, int] = field(default_factory=dict, init=False)
    _guard: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)
    _tasks: tuple[asyncio.Task[None], ...] = field(default=(), init=False)

    async def start(self) -> None:
        """Snapshot committed heads as the live baseline, then run listen + poll loops."""
        self._cursors = dict(await self.source.heads())
        self._tasks = (
            asyncio.create_task(self._listen_forever(), name="events-listen"),
            asyncio.create_task(self._poll_forever(), name="events-poll"),
        )

    async def stop(self) -> None:
        """Cancel both loops and wait for them to finish."""
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = ()

    async def poll_once(self) -> None:
        """Recovery sweep: deliver anything committed past each mission's cursor."""
        heads = await self.source.heads()
        for mission_id, last_seq in heads.items():
            await self.advance(mission_id, last_seq)

    async def advance(self, mission_id: str, target_seq: int) -> None:
        """Deliver rows in (cursor, target] in order, exactly once; drop private types."""
        async with self._guard:
            cursor = self._cursors.get(mission_id, 0)
            if target_seq <= cursor:
                return
            rows = await self.source.for_mission(mission_id, after_seq=cursor, up_to_seq=target_seq)
            for row in rows:
                public = project(row)
                if public is not None:
                    self.hub.publish(mission_id, public)
            self._cursors[mission_id] = target_seq

    async def _listen_forever(self) -> None:
        while True:
            try:
                async for event_id in self.notifications():
                    await self._on_notification(event_id)
                await asyncio.sleep(self.retry_delay_seconds)  # stream ended; pace reconnect
            except asyncio.CancelledError:
                raise
            except Exception as error:  # recovery poll keeps flowing while we retry
                _logger.warning(
                    "events.listen_failed",
                    error_type=type(error).__name__,
                    retry_in_seconds=self.retry_delay_seconds,
                )
                await asyncio.sleep(self.retry_delay_seconds)

    async def _on_notification(self, event_id: int) -> None:
        row = await self.source.by_id(event_id)
        if row is not None:
            await self.advance(row.mission_id, row.seq)

    async def _poll_forever(self) -> None:
        while True:
            await asyncio.sleep(self.poll_interval_seconds)
            await self.poll_once()
