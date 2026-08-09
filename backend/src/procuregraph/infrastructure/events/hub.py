"""MissionEventHub: in-process fan-out of public ledger events, per mission.

One broadcaster publishes; every SSE subscriber owns a private queue. This is
the ADR-001 in-process hub — never one LISTEN connection per SSE client.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from procuregraph.application.ports.public_events import PublicEvent


@dataclass
class Subscription:
    """One subscriber's live queue; close() detaches it from the hub."""

    hub: MissionEventHub
    mission_id: str
    queue: asyncio.Queue[PublicEvent]

    async def get(self) -> PublicEvent:
        return await self.queue.get()

    def close(self) -> None:
        self.hub.unsubscribe(self.mission_id, self.queue)


class MissionEventHub:
    """Per-mission subscriber queues; the broadcaster publishes, SSE streams consume."""

    def __init__(self) -> None:
        self._queues: dict[str, set[asyncio.Queue[PublicEvent]]] = {}

    def subscribe(self, mission_id: str) -> Subscription:
        queue: asyncio.Queue[PublicEvent] = asyncio.Queue()
        self._queues.setdefault(mission_id, set()).add(queue)
        return Subscription(hub=self, mission_id=mission_id, queue=queue)

    def unsubscribe(self, mission_id: str, queue: asyncio.Queue[PublicEvent]) -> None:
        queues = self._queues.get(mission_id)
        if queues is None:
            return
        queues.discard(queue)
        if not queues:
            del self._queues[mission_id]

    def publish(self, mission_id: str, event: PublicEvent) -> None:
        for queue in self._queues.get(mission_id, ()):
            queue.put_nowait(event)

    def subscriber_count(self, mission_id: str) -> int:
        return len(self._queues.get(mission_id, ()))
