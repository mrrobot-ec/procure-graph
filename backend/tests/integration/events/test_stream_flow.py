"""End-to-end ledger streaming: NOTIFY wake-ups, poll recovery, SSE resume, gapless order.

The broadcaster here runs with a 60s listen-retry delay so the killed-LISTEN
test proves delivery came from the short poll, never from a fast reconnect.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from procuregraph.domain.evidence.envelope import EventDraft, EventEnvelope
from procuregraph.domain.evidence.ledger import ChainedEvent, verify_chain
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.events import (
    EventBroadcaster,
    EventReader,
    LedgerEventAppender,
    MissionEventHub,
    PostgresListener,
    listen_dsn,
)
from procuregraph.infrastructure.events.projections import project
from procuregraph.interfaces.api.sse import EventStreamState, router
from tests.integration.db.seeding import seed_mission
from tests.integration.events.sse_client import SseAsgiClient

CANARY = "internal_card_number"


@dataclass
class StreamStack:
    mission_id: str
    app: FastAPI
    appender: LedgerEventAppender
    broadcaster: EventBroadcaster
    listener: PostgresListener
    hub: MissionEventHub
    reader: EventReader


@pytest.fixture
async def stack(
    engine: AsyncEngine, migrated_database: str, conn: AsyncConnection
) -> AsyncIterator[StreamStack]:
    mission = await seed_mission(conn)
    await conn.commit()
    hub = MissionEventHub()
    reader = EventReader(engine)
    listener = PostgresListener(dsn=listen_dsn(migrated_database))
    broadcaster = EventBroadcaster(
        source=reader,
        hub=hub,
        notifications=listener.notifications,
        poll_interval_seconds=0.1,
        retry_delay_seconds=60.0,
    )
    await broadcaster.start()
    app = FastAPI()
    app.include_router(router)
    app.state.event_stream = EventStreamState(hub=hub, replay=reader, project=project)
    yield StreamStack(
        mission_id=mission.mission_id,
        app=app,
        appender=LedgerEventAppender(engine),
        broadcaster=broadcaster,
        listener=listener,
        hub=hub,
        reader=reader,
    )
    await broadcaster.stop()


def pool_draft(amount_minor: int, extra: dict[str, object] | None = None) -> EventDraft:
    payload: dict[str, object] = {"pool_key": "purchase", "amount_minor": amount_minor}
    payload.update(extra or {})
    return EventDraft(
        event_type="pool.allocated",
        occurred_at=datetime.now(tz=UTC),
        payload=payload,  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )


def stream_path(mission_id: str) -> str:
    return f"/missions/{mission_id}/events"


async def test_an_appended_event_streams_its_public_projection_only(stack: StreamStack) -> None:
    async with SseAsgiClient(stack.app, stream_path(stack.mission_id)) as client:
        assert client.status == 200
        stored = await stack.appender.append(
            stack.mission_id,
            pool_draft(500, {"journal_ids": [7], CANARY: "4111-1111-1111-1111"}),
            trace_id="trace-int-1",
        )
        frame = await client.next_frame()
        assert frame.event_id == "1"
        assert CANARY not in frame.data
        assert json.loads(frame.data) == {
            "data": {"amountMinor": 500, "poolKey": "purchase"},
            "missionId": stack.mission_id,
            "occurredAt": stored.occurred_at.astimezone(UTC).isoformat(),
            "proof": {
                "hash": stored.event_hash.hex(),
                "journalIds": [7],
                "traceId": "trace-int-1",
            },
            "schemaVersion": 1,
            "seq": 1,
            "type": "pool.allocated",
        }

        await stack.appender.append(
            stack.mission_id,
            EventDraft(
                event_type="internal.reconciliation_note",
                occurred_at=datetime.now(tz=UTC),
                payload={"note": "never public"},
            ),
        )
        await stack.appender.append(stack.mission_id, pool_draft(300))
        follow_up = await client.next_frame()
        assert follow_up.event_id == "3"
        assert json.loads(follow_up.data)["data"]["amountMinor"] == 300


async def test_reconnect_with_last_event_id_replays_exactly_the_gap(stack: StreamStack) -> None:
    await stack.appender.append(stack.mission_id, pool_draft(1))
    await stack.appender.append(stack.mission_id, pool_draft(2))

    async with SseAsgiClient(stack.app, stream_path(stack.mission_id)) as client:
        first_ids = [(await client.next_frame()).event_id, (await client.next_frame()).event_id]
        assert first_ids == ["1", "2"]

    await asyncio.sleep(0)  # let the closed stream's cleanup detach its subscription
    assert stack.hub.subscriber_count(stack.mission_id) == 0

    await stack.appender.append(stack.mission_id, pool_draft(3))
    await stack.appender.append(stack.mission_id, pool_draft(4))

    async with SseAsgiClient(
        stack.app, stream_path(stack.mission_id), headers={"Last-Event-ID": "2"}
    ) as client:
        replayed = [(await client.next_frame()).event_id, (await client.next_frame()).event_id]
        assert replayed == ["3", "4"]
        await client.expect_quiet(0.5)


async def test_poll_recovery_delivers_after_the_listen_connection_is_killed(
    stack: StreamStack, conn: AsyncConnection
) -> None:
    async with SseAsgiClient(stack.app, stream_path(stack.mission_id)) as client:
        await stack.appender.append(stack.mission_id, pool_draft(1))
        assert (await client.next_frame()).event_id == "1"

        assert stack.listener.backend_pid is not None
        await conn.execute(
            text("SELECT pg_terminate_backend(:pid)"), {"pid": stack.listener.backend_pid}
        )
        await conn.rollback()
        await asyncio.sleep(0.2)  # let the listen task hit the error and enter its 60s retry

        await stack.appender.append(stack.mission_id, pool_draft(2))
        recovered = await client.next_frame(timeout=5.0)
        assert recovered.event_id == "2"


async def test_concurrent_appends_stay_gapless_in_stream_order(stack: StreamStack) -> None:
    async with SseAsgiClient(stack.app, stream_path(stack.mission_id)) as client:
        first, second = await asyncio.gather(
            stack.appender.append(stack.mission_id, pool_draft(10)),
            stack.appender.append(stack.mission_id, pool_draft(20)),
        )
        assert sorted((first.seq, second.seq)) == [1, 2]

        streamed = [(await client.next_frame()).event_id, (await client.next_frame()).event_id]
        assert streamed == ["1", "2"]

    rows = await stack.reader.for_mission(stack.mission_id, after_seq=0)
    assert [row.seq for row in rows] == [1, 2]
    assert rows[0].prev_hash is None
    assert rows[1].prev_hash == rows[0].event_hash
    verify_chain(
        [
            ChainedEvent(
                envelope=EventEnvelope(
                    hash_version=1,
                    prev_hash=row.prev_hash,
                    mission_id=MissionId(UUID(row.mission_id)),
                    seq=row.seq,
                    event_type=row.event_type,
                    schema_version=row.schema_version,
                    causation_id=row.causation_id,
                    task_id=None,
                    payment_id=None,
                    occurred_at=row.occurred_at,
                    payload=row.payload,
                ),
                event_hash=row.event_hash,
            )
            for row in rows
        ]
    )


async def test_the_appender_advances_the_locked_ledger_head(stack: StreamStack) -> None:
    stored = await stack.appender.append(stack.mission_id, pool_draft(5))
    heads = await stack.reader.heads()
    assert heads[stack.mission_id] == 1
    fetched = await stack.reader.by_id(stored.id)
    assert fetched is not None
    assert fetched.event_hash == stored.event_hash
    assert await stack.reader.by_id(stored.id + 999_999) is None
    bounded = await stack.reader.for_mission(stack.mission_id, after_seq=0, up_to_seq=1)
    assert [row.seq for row in bounded] == [1]
