"""Cross-adapter fixtures used by the shared contract suites."""

from collections.abc import Callable

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from procuregraph.application.ports.unit_of_work import UnitOfWork
from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from tests.integration.db.conftest import (
    database_url,
    engine,
    migrated_database,
    postgres_container,
)
from tests.unit.application.fakes import Stores
from tests.unit.application.fakes import uow_factory as fake_uow_factory
from tests.unit.infrastructure.rails.rain.live.conftest import card_request, rain_ports


@pytest.fixture(params=("fake", "sql"), ids=("in-memory-fake", "postgres-sql"))
def contract_uow_factory(
    request: pytest.FixtureRequest, engine: AsyncEngine
) -> Callable[[], UnitOfWork]:
    """Return the same consumer-facing UoW factory for both implementations."""
    if request.param == "fake":
        stores = Stores()
        return fake_uow_factory(stores)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    return lambda: SqlAlchemyUnitOfWork(sessions)


__all__ = [
    "card_request",
    "contract_uow_factory",
    "database_url",
    "engine",
    "migrated_database",
    "postgres_container",
    "rain_ports",
]
