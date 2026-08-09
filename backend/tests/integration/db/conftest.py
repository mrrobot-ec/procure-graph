"""DB integration fixtures: one postgres:16 container per session, migrated once.

Tests connect through an async SQLAlchemy engine. Isolation comes from unique
UUIDs per test, never truncation (several tables forbid it by design).
"""

import os
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, pool, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from testcontainers.community.postgres import PostgresContainer

BACKEND_DIR = Path(__file__).resolve().parents[3]


def pytest_configure(config: pytest.Config) -> None:
    # The repo-wide addopts gate coverage at 100% across procuregraph. A run
    # scoped to the integration suite exercises DDL in PostgreSQL, not Python
    # packages, so the gate would fail vacuously. Clamp it ONLY when every
    # collection arg targets tests/integration — full-suite runs keep the gate.
    # The clamp must hit the cov plugin's own options namespace: it snapshots
    # options before this (non-root) conftest registers.
    args = [str(a).replace(os.sep, "/") for a in config.args]
    if args and all("tests/integration" in a for a in args):
        config.option.cov_fail_under = 0
        cov_plugin = config.pluginmanager.get_plugin("_cov")
        if cov_plugin is not None:
            cov_plugin.options.cov_fail_under = 0


@contextmanager
def migrator_env(url: str) -> Iterator[None]:
    """Point MIGRATOR_DATABASE_URL at the given database for one alembic call."""
    previous = os.environ.get("MIGRATOR_DATABASE_URL")
    os.environ["MIGRATOR_DATABASE_URL"] = url
    try:
        yield
    finally:
        if previous is None:
            del os.environ["MIGRATOR_DATABASE_URL"]
        else:
            os.environ["MIGRATOR_DATABASE_URL"] = previous


def alembic_config() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    with PostgresContainer("postgres:16", driver="psycopg") as container:
        yield container


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer) -> str:
    return postgres_container.get_connection_url()


def bootstrap_roles(url: str) -> None:
    """Run the cluster-administrator role bootstrap exactly as the stack does.

    Roles and their LOGIN attribute are owned by `alembic/bootstrap_roles.sql`
    and run BEFORE Alembic (design/02 §8); migrations own grants only, because
    `ALTER ROLE ... LOGIN` needs CREATEROLE, which `migrator` deliberately lacks.
    Skipping this step here would test a sequence no deployment ever performs.
    """
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.begin() as connection:
            connection.execute(
                text((BACKEND_DIR / "alembic" / "bootstrap_roles.sql").read_text(encoding="utf-8"))
            )
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def migrated_database(database_url: str) -> str:
    """Bootstrap roles, then upgrade to head exactly once; tests share it."""
    bootstrap_roles(database_url)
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
    """Superuser connection; tests commit explicitly (deferred triggers fire then)."""
    async with engine.connect() as connection:
        yield connection


@pytest.fixture
async def app_conn(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """Connection running as the app_rw role (privilege tests)."""
    async with engine.connect() as connection:
        await connection.execute(text("SET ROLE app_rw"))
        yield connection
