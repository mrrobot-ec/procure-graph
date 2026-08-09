"""Shared fixtures: settings, ASGI test client, and a respx-mocked facilitator.

respx patches httpx's HTTP transports only, so the ASGI test client (in-app
calls) passes through untouched while the gate's facilitator calls and the
merchant-auth calls hit the mocks.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import httpx
import pytest
import respx
from testcontainers.community.postgres import PostgresContainer

from providers_mock.app import create_app
from providers_mock.dedup.memory import InMemoryReplayStore
from providers_mock.migrations.bootstrap import asyncpg_dsn, migrate
from providers_mock.settings import Settings

FACILITATOR_URL = "http://facilitator.test"
MOCK_RAIN_URL = "http://backend.test/mock-rain/authorize"
SELLER_ADDRESS = "0x00000000000000000000000000000000000Se11e"

SUPPORTED_RESPONSE = {
    "kinds": [{"x402Version": 2, "scheme": "exact", "network": "eip155:10143"}],
    "extensions": [],
}
SETTLE_SUCCESS = {
    "success": True,
    "payer": "0xPayer",
    "transaction": "0x" + "ab" * 32,
    "network": "eip155:10143",
}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        facilitator_url=FACILITATOR_URL,
        seller_address=SELLER_ADDRESS,
        mock_rain_url=MOCK_RAIN_URL,
        latency_scale=0.0,
        database_url=None,
        memory_replay_store=True,
    )


@pytest.fixture(scope="session")
def postgres_dsn() -> str:
    """Run the shared replay-store contract against real PostgreSQL 16."""
    with PostgresContainer("postgres:16-alpine") as postgres:
        yield postgres.get_connection_url()


@pytest.fixture
async def app_rw_dsn(postgres_dsn: str) -> str:
    """Migrate as the owner, then return the deployed app_rw login URL."""
    admin = await asyncpg.connect(asyncpg_dsn(postgres_dsn))
    try:
        await admin.execute(
            """
            DO $roles$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN
                    CREATE ROLE app_rw LOGIN PASSWORD 'app_rw';
                ELSE
                    ALTER ROLE app_rw WITH LOGIN PASSWORD 'app_rw';
                END IF;
            END
            $roles$;
            GRANT CONNECT ON DATABASE test TO app_rw;
            GRANT USAGE ON SCHEMA public TO app_rw;
            """
        )
    finally:
        await admin.close()
    await migrate(postgres_dsn)
    parsed = urlsplit(asyncpg_dsn(postgres_dsn))
    host = parsed.hostname or "localhost"
    port = f":{parsed.port}" if parsed.port is not None else ""
    return urlunsplit((parsed.scheme, f"app_rw:app_rw@{host}{port}", parsed.path, "", ""))


@pytest.fixture
def store() -> InMemoryReplayStore:
    return InMemoryReplayStore()


@pytest.fixture
async def client(
    settings: Settings, store: InMemoryReplayStore
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings=settings, store=store)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://providers.test") as c:
        yield c


@dataclass(frozen=True)
class FacilitatorMock:
    supported: respx.Route
    verify: respx.Route
    settle: respx.Route


@pytest.fixture
def facilitator(respx_mock: respx.MockRouter) -> FacilitatorMock:
    """Mock a healthy facilitator: /supported, /verify ok, /settle ok."""
    supported = respx_mock.get(f"{FACILITATOR_URL}/supported").respond(200, json=SUPPORTED_RESPONSE)
    verify = respx_mock.post(f"{FACILITATOR_URL}/verify").respond(
        200, json={"isValid": True, "payer": "0xPayer"}
    )
    settle = respx_mock.post(f"{FACILITATOR_URL}/settle").respond(200, json=SETTLE_SUCCESS)
    return FacilitatorMock(supported=supported, verify=verify, settle=settle)
