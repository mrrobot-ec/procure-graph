"""PostgresReplayStore contract and real-database concurrency tests."""

import asyncio

import asyncpg
import pytest

from providers_mock.dedup.port import ClaimStatus, ReplayStore
from providers_mock.dedup.postgres import PostgresReplayStore
from providers_mock.migrations.bootstrap import asyncpg_dsn, migrate

from .replay_store_contract import ReplayStoreContract


class TestPostgresReplayStore(ReplayStoreContract):
    @pytest.fixture(autouse=True)
    def configure_dsn(self, app_rw_dsn: str) -> None:
        self._dsn = app_rw_dsn

    def make_store(self) -> PostgresReplayStore:
        return PostgresReplayStore(self._dsn)

    async def close_store(self, store: ReplayStore) -> None:
        assert isinstance(store, PostgresReplayStore)
        await store.close()


async def test_concurrent_claim_has_exactly_one_executor(app_rw_dsn: str) -> None:
    stores = (PostgresReplayStore(app_rw_dsn), PostgresReplayStore(app_rw_dsn))
    executions: list[int] = []

    async def execute_if_winner(index: int, store: PostgresReplayStore) -> ClaimStatus:
        result = await store.claim("concurrent-contract", "pay_concurrent", "same-hash")
        if result.status is ClaimStatus.CLAIMED:
            executions.append(index)
        return result.status

    try:
        statuses = await asyncio.gather(
            *(execute_if_winner(index, store) for index, store in enumerate(stores))
        )
    finally:
        await asyncio.gather(*(store.close() for store in stores))

    assert len(executions) == 1
    assert sorted(statuses) == [ClaimStatus.CLAIMED, ClaimStatus.IN_PROGRESS]


async def test_one_store_initializes_its_pool_once_under_concurrency(app_rw_dsn: str) -> None:
    store = PostgresReplayStore(app_rw_dsn)
    try:
        results = await asyncio.gather(
            store.claim("pool-init", "pay_a", "hash"),
            store.claim("pool-init", "pay_b", "hash"),
        )
    finally:
        await store.close()

    assert [result.status for result in results] == [ClaimStatus.CLAIMED, ClaimStatus.CLAIMED]


@pytest.mark.parametrize(
    "invalid_response",
    [
        "[]",
        '{"body":[],"payment_response_header":"header"}',
        '{"body":{},"payment_response_header":7}',
        '{"body":{},"payment_response_header":"header","status_code":"402"}',
        '{"body":{},"payment_response_header":"header","status_code":true}',
    ],
)
async def test_completed_row_with_invalid_response_shape_is_rejected(
    app_rw_dsn: str, invalid_response: str
) -> None:
    store = PostgresReplayStore(app_rw_dsn)
    scope = f"invalid-response:{invalid_response}"
    await store.claim(scope, "pay_invalid", "hash")
    connection = await asyncpg.connect(app_rw_dsn)
    try:
        await connection.execute(
            """
            UPDATE x402_replay
            SET status = 'completed', response = $3::jsonb
            WHERE scope = $1 AND payment_id = $2
            """,
            scope,
            "pay_invalid",
            invalid_response,
        )
    finally:
        await connection.close()

    try:
        with pytest.raises(TypeError, match=r"x402_replay\.response"):
            await store.claim(scope, "pay_invalid", "hash")
    finally:
        await store.close()


async def test_bootstrap_is_idempotent_and_app_role_has_only_row_dml(
    postgres_dsn: str, app_rw_dsn: str
) -> None:
    await migrate(postgres_dsn)
    await migrate(postgres_dsn)
    connection = await asyncpg.connect(app_rw_dsn)
    try:
        privileges = await connection.fetchrow(
            """
            SELECT
                has_table_privilege(current_user, 'x402_replay', 'SELECT') AS can_select,
                has_table_privilege(current_user, 'x402_replay', 'INSERT') AS can_insert,
                has_table_privilege(current_user, 'x402_replay', 'UPDATE') AS can_update,
                has_table_privilege(current_user, 'x402_replay', 'DELETE') AS can_delete,
                has_table_privilege(current_user, 'x402_replay', 'TRUNCATE') AS can_truncate,
                has_table_privilege(current_user, 'x402_replay', 'REFERENCES') AS can_reference,
                has_table_privilege(current_user, 'x402_replay', 'TRIGGER') AS can_trigger,
                has_schema_privilege(current_user, 'public', 'CREATE') AS can_create
            """
        )
    finally:
        await connection.close()

    assert privileges is not None
    assert tuple(privileges.values()) == (True, True, True, True, False, False, False, False)


@pytest.mark.parametrize(
    ("dsn", "expected"),
    [
        ("postgresql://user:pass@db/test", "postgresql://user:pass@db/test"),
        ("postgresql+psycopg://user:pass@db/test", "postgresql://user:pass@db/test"),
    ],
)
def test_asyncpg_dsn_strips_sqlalchemy_driver(dsn: str, expected: str) -> None:
    assert asyncpg_dsn(dsn) == expected
