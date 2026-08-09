"""Event-stream integration fixtures: one postgres:16 container, migrated once."""

import os
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from testcontainers.community.postgres import PostgresContainer

from tests.integration.db.conftest import alembic_config, migrator_env


def pytest_configure(config: pytest.Config) -> None:
    # Same clamp as tests/integration/db/conftest.py: integration-only runs
    # exercise PostgreSQL flows, not Python packages, so the repo-wide 100%
    # coverage gate would fail vacuously; mixed unit+integration runs keep it.
    args = [str(a).replace(os.sep, "/") for a in config.args]
    if args and all("tests/integration" in a for a in args):
        config.option.cov_fail_under = 0
        cov_plugin = config.pluginmanager.get_plugin("_cov")
        if cov_plugin is not None:
            cov_plugin.options.cov_fail_under = 0


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    with PostgresContainer("postgres:16", driver="psycopg") as container:
        yield container


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer) -> str:
    return postgres_container.get_connection_url()


@pytest.fixture(scope="session")
def migrated_database(database_url: str) -> str:
    """Upgrade the session database to head exactly once; tests share it."""
    with migrator_env(database_url):
        command.upgrade(alembic_config(), "head")
    return database_url


@pytest.fixture
async def engine(migrated_database: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(migrated_database, poolclass=pool.NullPool)
    yield engine
    await engine.dispose()


@pytest.fixture
async def conn(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """Superuser connection; tests commit explicitly."""
    async with engine.connect() as connection:
        yield connection
