"""Graph integration fixtures: one postgres:16 container, real AsyncPostgresSaver.

The checkpointer manages its own tables via setup(); no alembic here. Coverage
is clamped for integration-scoped runs exactly like tests/integration/db does —
these tests exercise PostgreSQL behavior, not Python branches.
"""

import os
from collections.abc import Iterator

import pytest
from testcontainers.community.postgres import PostgresContainer


def pytest_configure(config: pytest.Config) -> None:
    args = [str(a).replace(os.sep, "/") for a in config.args]
    if args and all("tests/integration" in a for a in args):
        config.option.cov_fail_under = 0
        cov_plugin = config.pluginmanager.get_plugin("_cov")
        if cov_plugin is not None:
            cov_plugin.options.cov_fail_under = 0


@pytest.fixture(scope="session")
def graph_pg_dsn() -> Iterator[str]:
    with PostgresContainer("postgres:16") as container:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(5432)
        yield (
            f"postgresql://{container.username}:{container.password}"
            f"@{host}:{port}/{container.dbname}"
        )
