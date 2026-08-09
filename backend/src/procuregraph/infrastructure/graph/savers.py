"""Checkpointer wiring: AsyncPostgresSaver in the `langgraph` schema, or in-memory.

The postgres helper is an async context manager meant to stay open for the whole
app lifetime (letting it exit closes the connection under the compiled graph);
`setup()` runs its idempotent migrations at boot. Tests use the memory factory.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

LANGGRAPH_SCHEMA = "langgraph"


def memory_checkpointer() -> InMemorySaver:
    """The test-suite checkpointer: full interrupt/resume semantics, no IO."""
    return InMemorySaver()


def dsn_with_search_path(dsn: str, schema: str = LANGGRAPH_SCHEMA) -> str:
    """Pin the connection's search_path so checkpoint tables live in one schema."""
    scheme, netloc, path, query, fragment = urlsplit(dsn)
    options = f"-csearch_path={schema}"
    pairs = [pair for pair in query.split("&") if pair and not pair.startswith("options=")]
    pairs.append(urlencode({"options": options}, quote_via=quote))
    return urlunsplit((scheme, netloc, path, "&".join(pairs), fragment))


@asynccontextmanager
async def postgres_checkpointer(
    dsn: str, schema: str = LANGGRAPH_SCHEMA
) -> AsyncIterator[AsyncPostgresSaver]:
    """Open the app-lifetime saver: create the schema, run setup(), yield it."""
    async with AsyncPostgresSaver.from_conn_string(dsn_with_search_path(dsn, schema)) as saver:
        # The schema is infrastructure: `alembic/bootstrap_roles.sql` creates it,
        # owned by app_rw. Issuing CREATE SCHEMA here would require DB-level
        # CREATE on the application role — a privilege it deliberately lacks —
        # and PostgreSQL checks that even for IF NOT EXISTS on an existing schema.
        exists = await saver.conn.execute(  # type: ignore[union-attr]  # from_conn_string always yields a single connection, not a pool
            "SELECT 1 FROM pg_namespace WHERE nspname = %s", (schema,)
        )
        if await exists.fetchone() is None:
            await saver.conn.execute(f'CREATE SCHEMA "{schema}"')  # type: ignore[union-attr]  # single connection, see above
        await saver.setup()
        yield saver
