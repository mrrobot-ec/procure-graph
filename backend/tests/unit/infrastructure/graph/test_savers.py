"""Checkpointer helpers: memory factory and the search_path-pinned DSN."""

from contextlib import asynccontextmanager

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from procuregraph.infrastructure.graph import savers
from procuregraph.infrastructure.graph.savers import (
    LANGGRAPH_SCHEMA,
    dsn_with_search_path,
    memory_checkpointer,
)


def test_the_memory_factory_returns_a_fresh_saver() -> None:
    first = memory_checkpointer()
    assert isinstance(first, InMemorySaver)
    assert first is not memory_checkpointer()


def test_the_dsn_gains_the_langgraph_search_path() -> None:
    dsn = dsn_with_search_path("postgresql://app:pw@db:5432/procuregraph")
    assert dsn == ("postgresql://app:pw@db:5432/procuregraph?options=-csearch_path%3Dlanggraph")


def test_an_existing_query_string_is_preserved_and_options_replaced() -> None:
    dsn = dsn_with_search_path(
        "postgresql://app:pw@db/procuregraph?sslmode=disable&options=-cfoo",
        schema="langgraph",
    )
    assert "sslmode=disable" in dsn
    assert dsn.count("options=") == 1
    assert "search_path%3Dlanggraph" in dsn


def test_the_default_schema_is_langgraph() -> None:
    assert LANGGRAPH_SCHEMA == "langgraph"


@pytest.mark.parametrize("schema_exists", [True, False])
async def test_postgres_checkpointer_creates_the_schema_only_when_absent(
    monkeypatch: object,
    schema_exists: bool,
) -> None:
    """Orchestration order only; the real saver runs in the integration suite.

    The application role deliberately lacks database-level CREATE, and
    PostgreSQL checks that even for `CREATE SCHEMA IF NOT EXISTS` on a schema
    that already exists — so an existing schema must not be re-created.
    """
    calls: list[str] = []

    class StubCursor:
        async def fetchone(self) -> tuple[int] | None:
            return (1,) if schema_exists else None

    class StubConn:
        async def execute(self, sql: str, parameters: object = None) -> StubCursor:
            del parameters
            calls.append(sql)
            return StubCursor()

    class StubSaver:
        conn = StubConn()

        async def setup(self) -> None:
            calls.append("setup")

    @asynccontextmanager
    async def stub_from_conn_string(dsn: str):
        calls.append(dsn)
        yield StubSaver()

    mp = monkeypatch
    assert isinstance(mp, pytest.MonkeyPatch)
    mp.setattr(savers.AsyncPostgresSaver, "from_conn_string", staticmethod(stub_from_conn_string))
    async with savers.postgres_checkpointer("postgresql://app:pw@db/x") as saver:
        assert isinstance(saver, StubSaver)
    assert calls[0].endswith("options=-csearch_path%3Dlanggraph")
    assert "pg_namespace" in calls[1]
    if schema_exists:
        assert calls[2] == "setup"
    else:
        assert calls[2] == 'CREATE SCHEMA "langgraph"'
        assert calls[3] == "setup"
