"""PostgresListener behavior through a faked psycopg boundary."""

from collections.abc import AsyncIterator

import psycopg
import pytest

from procuregraph.infrastructure.events.listener import PostgresListener


class FakeInfo:
    backend_pid = 4242


class FakeNotify:
    def __init__(self, payload: str) -> None:
        self.payload = payload


class FakeConnection:
    def __init__(self, payloads: list[str]) -> None:
        self.payloads = payloads
        self.closed = False
        self.info = FakeInfo()

    async def execute(self, query: object) -> None:
        self.listened = str(query)

    async def notifies(self) -> AsyncIterator[FakeNotify]:
        for payload in self.payloads:
            yield FakeNotify(payload)

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def connections(monkeypatch: pytest.MonkeyPatch) -> list[FakeConnection]:
    created: list[FakeConnection] = []

    async def fake_connect(dsn: str, *, autocommit: bool) -> FakeConnection:
        assert autocommit is True
        assert dsn == "postgresql://app:pw@db:5432/procuregraph"
        connection = FakeConnection(["7", "8"])
        created.append(connection)
        return connection

    monkeypatch.setattr(psycopg.AsyncConnection, "connect", fake_connect)
    return created


async def test_notifications_yield_event_ids_and_close_the_connection(
    connections: list[FakeConnection],
) -> None:
    listener = PostgresListener(dsn="postgresql://app:pw@db:5432/procuregraph")
    received = [event_id async for event_id in listener.notifications()]
    assert received == [7, 8]
    assert listener.backend_pid == 4242
    assert connections[0].closed


async def test_an_abandoned_stream_still_closes_the_connection(
    connections: list[FakeConnection],
) -> None:
    listener = PostgresListener(dsn="postgresql://app:pw@db:5432/procuregraph")
    stream = listener.notifications()
    assert await anext(stream) == 7
    await stream.aclose()
    assert connections[0].closed
