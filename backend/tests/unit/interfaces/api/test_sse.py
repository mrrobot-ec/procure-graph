"""SSE endpoint: Last-Event-ID resume math, replay-then-live merge, cleanup."""

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from sse_starlette.sse import EventSourceResponse
from starlette.requests import Request

from procuregraph.infrastructure.events.hub import MissionEventHub
from procuregraph.infrastructure.events.projections import PublicEvent, project
from procuregraph.interfaces.api.sse import (
    EventStreamState,
    _mission_stream,
    mission_events,
    resume_seq,
    router,
)
from tests.unit.infrastructure.events.conftest import MISSION, stored_event

PRIVATE_TYPE = "internal.reconciliation_note"


class FakeReplay:
    def __init__(self, rows: list[object]) -> None:
        self.rows = rows

    async def for_mission(
        self, mission_id: str, after_seq: int, up_to_seq: int | None = None
    ) -> tuple[object, ...]:
        return tuple(
            row
            for row in self.rows
            if row.mission_id == mission_id
            and row.seq > after_seq
            and (up_to_seq is None or row.seq <= up_to_seq)
        )


def state_with(rows: list[object]) -> tuple[EventStreamState, MissionEventHub]:
    hub = MissionEventHub()
    return EventStreamState(hub=hub, replay=FakeReplay(rows), project=project), hub


class TestResumeSeq:
    @pytest.mark.parametrize(
        ("header", "expected"),
        [
            (None, 0),
            ("", 0),
            ("   ", 0),
            ("0", 0),
            ("7", 7),
            (" 12 ", 12),
            ("-3", 0),
            ("4.5", 0),
            ("abc", 0),
        ],
    )
    def test_resume_math(self, header: str | None, expected: int) -> None:
        assert resume_seq(header) == expected


class TestMissionStream:
    async def test_replays_public_rows_after_the_resume_point_then_serves_live(self) -> None:
        rows = [
            stored_event(seq=1),
            stored_event(seq=2),
            stored_event(seq=3, event_type=PRIVATE_TYPE),
            stored_event(seq=4),
        ]
        state, hub = state_with(rows)
        stream = _mission_stream(state, MISSION, after_seq=1)

        replayed = [await anext(stream), await anext(stream)]
        assert [message["id"] for message in replayed] == ["2", "4"]
        assert json.loads(replayed[0]["data"])["seq"] == 2
        assert "event" not in replayed[0]  # default messages drive EventSource.onmessage

        live = project(stored_event(seq=5))
        assert live is not None
        hub.publish(MISSION, live)
        message = await asyncio.wait_for(anext(stream), timeout=2)
        assert message["id"] == "5"
        await stream.aclose()

    async def test_live_events_at_or_below_the_replay_cursor_are_dropped(self) -> None:
        state, hub = state_with([stored_event(seq=1), stored_event(seq=2)])
        stream = _mission_stream(state, MISSION, after_seq=0)
        assert [(await anext(stream))["id"], (await anext(stream))["id"]] == ["1", "2"]

        hub.publish(MISSION, PublicEvent(seq=1, body={"seq": 1}))
        hub.publish(MISSION, PublicEvent(seq=2, body={"seq": 2}))
        hub.publish(MISSION, PublicEvent(seq=3, body={"seq": 3}))
        message = await asyncio.wait_for(anext(stream), timeout=2)
        assert message["id"] == "3"
        await stream.aclose()

    async def test_closing_the_stream_detaches_the_subscription(self) -> None:
        state, hub = state_with([])
        stream = _mission_stream(state, MISSION, after_seq=0)
        publish_task = asyncio.get_running_loop().create_task(_publish_soon(hub))
        message = await asyncio.wait_for(anext(stream), timeout=2)
        assert message["id"] == "1"
        await publish_task
        assert hub.subscriber_count(MISSION) == 1
        await stream.aclose()
        assert hub.subscriber_count(MISSION) == 0


async def _publish_soon(hub: MissionEventHub) -> None:
    await asyncio.sleep(0.01)
    hub.publish(MISSION, PublicEvent(seq=1, body={"seq": 1}))


class TestMissionEventsRoute:
    async def test_the_route_builds_an_sse_response_from_the_resume_header(self) -> None:
        state, _ = state_with([])
        app = FastAPI()
        app.include_router(router)
        app.state.event_stream = state
        request = Request(
            {
                "type": "http",
                "headers": [(b"last-event-id", b"2")],
                "app": app,
                "method": "GET",
                "path": f"/missions/{MISSION}/events",
                "query_string": b"",
            }
        )
        response = await mission_events(UUID(MISSION), request)
        assert isinstance(response, EventSourceResponse)
        assert response.status_code == 200

    def test_the_router_exposes_the_mission_events_path(self) -> None:
        paths = [route.path for route in router.routes]
        assert paths == ["/missions/{mission_id}/events"]

    async def test_state_reads_from_the_app_state_attribute(self) -> None:
        state, _ = state_with([])
        request = Request(
            {
                "type": "http",
                "headers": [],
                "app": SimpleNamespace(state=SimpleNamespace(event_stream=state)),
                "method": "GET",
                "path": "/x",
                "query_string": b"",
            }
        )
        response = await mission_events(UUID(MISSION), request)
        assert isinstance(response, EventSourceResponse)
