"""SqlPreparedPayloadStore: first-writer-wins, sealed at rest, byte-identical replay."""

from typing import Any, cast

import pytest

from procuregraph.infrastructure.rails.x402.crypto import SealError, unseal
from procuregraph.infrastructure.rails.x402.payload import PreparedPayload
from procuregraph.infrastructure.rails.x402.prepared_store import (
    SessionScopedPreparedPayloadStore,
    SqlPreparedPayloadStore,
)

SECRET = b"store-test-key"
KEY = "attempt:00000000-0000-0000-0000-0000000000aa"

FIRST = PreparedPayload(
    payment_id="pay_first",
    request_digest="digest-1",
    signature_header=b"PAYMENT-SIGNATURE-FIRST",
    amount_minor=1_800,
)
SECOND = PreparedPayload(
    payment_id="pay_second",
    request_digest="digest-1",
    signature_header=b"PAYMENT-SIGNATURE-SECOND",
    amount_minor=1_800,
)


class FakeSession:
    """Minimal async session over one in-memory `rail_operations` row per key."""

    def __init__(self, rows: dict[str, dict[str, object]]) -> None:
        self.rows = rows

    async def execute(self, statement: Any) -> Any:
        params = dict(statement.compile().params)
        key = cast("str | None", params.pop("idempotency_key_1", None))
        row = self.rows.get(key) if key is not None else None
        if statement.is_select:
            return _Result(None if row is None else {"prepared_payload": row["prepared_payload"]})
        if row is None:
            return _Result(None)
        # The guarded write is the first-writer-wins claim.
        if "prepared_payload IS NULL" in str(statement) and row["prepared_payload"] is not None:
            return _Result(None)
        row.update(params)
        return _Result(None)


class _Result:
    def __init__(self, row: dict[str, object] | None) -> None:
        self._row = row

    def mappings(self) -> "_Result":
        return self

    def one_or_none(self) -> dict[str, object] | None:
        return self._row


@pytest.fixture
def rows() -> dict[str, dict[str, object]]:
    return {KEY: {"prepared_payload": None, "status": "in_progress"}}


@pytest.fixture
def store(rows: dict[str, dict[str, object]]) -> SqlPreparedPayloadStore:
    return SqlPreparedPayloadStore(cast("Any", FakeSession(rows)), SECRET)


async def test_an_unclaimed_key_loads_nothing(store: SqlPreparedPayloadStore):
    assert await store.load("attempt:missing") is None


async def test_persist_first_stores_and_returns_the_payload(
    store: SqlPreparedPayloadStore, rows: dict[str, dict[str, object]]
):
    canonical = await store.persist_first(KEY, FIRST)

    assert canonical == FIRST
    assert rows[KEY]["status"] == "prepared"
    assert rows[KEY]["prepared_payload"] is not None


async def test_the_stored_bytes_are_sealed_not_plaintext(
    store: SqlPreparedPayloadStore, rows: dict[str, dict[str, object]]
):
    await store.persist_first(KEY, FIRST)

    sealed = cast("bytes", rows[KEY]["prepared_payload"])
    assert FIRST.signature_header not in sealed
    assert b"pay_first" not in sealed
    assert b"pay_first" in unseal(SECRET, sealed)


async def test_a_second_writer_reads_back_the_first_payload_verbatim(
    store: SqlPreparedPayloadStore,
):
    first = await store.persist_first(KEY, FIRST)
    second = await store.persist_first(KEY, SECOND)

    assert second == first, "the first signature wins; a retry never re-signs"
    assert second.signature_header == FIRST.signature_header


async def test_load_returns_byte_identical_signature_bytes(store: SqlPreparedPayloadStore):
    await store.persist_first(KEY, FIRST)

    loaded = await store.load(KEY)

    assert loaded is not None
    assert loaded.signature_header == FIRST.signature_header
    assert loaded.payment_id == FIRST.payment_id
    assert loaded.amount_minor == FIRST.amount_minor
    assert loaded.settlement_tx_hash is None


async def test_record_settlement_attaches_evidence_without_resigning(
    store: SqlPreparedPayloadStore,
):
    await store.persist_first(KEY, FIRST)

    await store.record_settlement(KEY, "0xdeadbeef")

    settled = await store.load(KEY)
    assert settled is not None
    assert settled.settlement_tx_hash == "0xdeadbeef"
    assert settled.signature_header == FIRST.signature_header


async def test_record_settlement_on_an_unknown_key_is_a_noop(store: SqlPreparedPayloadStore):
    await store.record_settlement("attempt:missing", "0xabc")

    assert await store.load("attempt:missing") is None


async def test_a_missing_row_falls_back_to_the_caller_payload(
    rows: dict[str, dict[str, object]],
):
    store = SqlPreparedPayloadStore(cast("Any", FakeSession(rows)), SECRET)

    canonical = await store.persist_first("attempt:absent", FIRST)

    assert canonical == FIRST


async def test_a_foreign_key_cannot_decrypt_the_payload(
    store: SqlPreparedPayloadStore, rows: dict[str, dict[str, object]]
):
    await store.persist_first(KEY, FIRST)
    hostile = SqlPreparedPayloadStore(cast("Any", FakeSession(rows)), b"wrong-key")

    with pytest.raises(SealError):
        await hostile.load(KEY)


class _RecordingSessions:
    """A sessionmaker stand-in that hands out one scripted session per call."""

    def __init__(self, session: object) -> None:
        self._session = session
        self.opened = 0

    def __call__(self) -> object:
        self.opened += 1
        return self._session


class _ScriptedSession:
    def __init__(self, sealed: bytes | None = None) -> None:
        self.sealed = sealed
        self.statements: list[object] = []

    async def execute(self, statement: object) -> "_ScriptedResult":
        self.statements.append(statement)
        return _ScriptedResult(self.sealed)

    def begin(self) -> "_ScriptedSession":
        return self

    async def __aenter__(self) -> "_ScriptedSession":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


class _ScriptedResult:
    def __init__(self, sealed: bytes | None) -> None:
        self._sealed = sealed

    def mappings(self) -> "_ScriptedResult":
        return self

    def one_or_none(self) -> dict[str, object] | None:
        return None if self._sealed is None else {"prepared_payload": self._sealed}


async def test_the_session_scoped_store_opens_its_own_transaction_per_write() -> None:
    session = _ScriptedSession()
    sessions = _RecordingSessions(session)
    store = SessionScopedPreparedPayloadStore(sessions, b"secret")  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    assert await store.load("k") is None
    prepared = PreparedPayload(
        payment_id="p", request_digest="d", signature_header=b"sig", amount_minor=5
    )
    # Signed bytes must survive on their own; an outer rollback must not erase
    # the claim the engine already acted on.
    assert await store.persist_first("k", prepared) == prepared
    await store.record_settlement("k", "0xabc")

    assert sessions.opened == 3
