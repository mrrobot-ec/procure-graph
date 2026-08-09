"""GET /missions/{mission_id}/events: SSE replay from Last-Event-ID, then live.

On connect the stream replays public events straight from the table, ordered by
seq, starting after the Last-Event-ID header (or 0); it then serves live events
from the in-process hub, deduplicating by seq. Every message's id IS the ledger
seq, so browser reconnects resume exactly where they left off. Heartbeat
comments (sse-starlette pings) keep proxies from idling the connection out.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol, cast
from uuid import UUID

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from procuregraph.application.ports.public_events import PublicEvent
from procuregraph.application.ports.stored_events import StoredEvent

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

HEARTBEAT_SECONDS: Final = 15
LAST_EVENT_ID_HEADER: Final = "Last-Event-ID"

router: Final = APIRouter()


class MissionReplaySource(Protocol):
    """The one query the SSE replay needs (consumer-driven port)."""

    async def for_mission(
        self, mission_id: str, after_seq: int, up_to_seq: int | None = None
    ) -> tuple[StoredEvent, ...]:
        """Fetch a mission's committed rows after a seq, in seq order."""
        ...


class EventSubscription(Protocol):
    async def get(self) -> PublicEvent: ...

    def close(self) -> None: ...


class EventHub(Protocol):
    def subscribe(self, mission_id: str) -> EventSubscription: ...


class EventProjector(Protocol):
    def __call__(self, row: StoredEvent) -> PublicEvent | None: ...


@dataclass(frozen=True)
class EventStreamState:
    """What the composition root wires onto app.state.event_stream for this router."""

    hub: EventHub
    replay: MissionReplaySource
    project: EventProjector


def resume_seq(header_value: str | None) -> int:
    """Parse Last-Event-ID resume math: absent or non-numeric values restart at 0."""
    if header_value is None:
        return 0
    stripped = header_value.strip()
    if not stripped.isdigit():
        return 0
    return int(stripped)


@router.get("/missions/{mission_id}/events")
async def mission_events(mission_id: UUID, request: Request) -> EventSourceResponse:
    """Stream the mission's public ledger projection; each message id is its seq."""
    # cast is confined to this boundary: Starlette's app.state is dynamically typed.
    state = cast("EventStreamState", request.app.state.event_stream)
    after_seq = resume_seq(request.headers.get(LAST_EVENT_ID_HEADER))
    return EventSourceResponse(
        _mission_stream(state, str(mission_id), after_seq), ping=HEARTBEAT_SECONDS
    )


async def _mission_stream(
    state: EventStreamState, mission_id: str, after_seq: int
) -> AsyncIterator[dict[str, str]]:
    subscription = state.hub.subscribe(mission_id)
    try:
        cursor = after_seq
        for row in await state.replay.for_mission(mission_id, after_seq=after_seq):
            cursor = row.seq
            public = state.project(row)
            if public is not None:
                yield _message(public)
        while True:
            event = await subscription.get()
            if event.seq <= cursor:
                continue
            cursor = event.seq
            yield _message(event)
    finally:
        subscription.close()


def _message(event: PublicEvent) -> dict[str, str]:
    return {"id": str(event.seq), "data": json.dumps(event.body, separators=(",", ":"))}
