"""Durable exact-request storage for scoped Rain issuance."""

from collections import deque

import pytest

from procuregraph.infrastructure.rails.rain.live.mapper import RainHttpRequest
from procuregraph.infrastructure.rails.rain.live.prepared_issuance import (
    PreparedRainIssuance,
    SessionScopedPreparedRainIssuanceStore,
    SqlPreparedRainIssuanceStore,
    _encode,
)
from procuregraph.infrastructure.rails.x402.crypto import seal

SECRET = b"prepared-issuance-test-secret"
PREPARED = PreparedRainIssuance(
    "POST",
    "/issuing/users/user/cards/scoped",
    {"amountInUSDCents": 1200, "allowedMccs": ["7372"]},
    {"Idempotency-Key": "issue:1", "sessionid": "sealed-session"},
)


class _Transaction:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *args: object) -> None:
        del args


class _Session:
    def __init__(self, scalars: tuple[bytes | None, ...]) -> None:
        self.scalars = deque(scalars)
        self.executed = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args: object) -> None:
        del args

    def begin(self) -> _Transaction:
        return _Transaction()

    async def scalar(self, statement: object) -> bytes | None:
        del statement
        return self.scalars.popleft()

    async def execute(self, statement: object) -> None:
        del statement
        self.executed += 1


class _Sessions:
    def __init__(self, session: _Session) -> None:
        self.session = session

    def __call__(self) -> _Session:
        return self.session


@pytest.mark.parametrize(
    "wire_request",
    [
        RainHttpRequest("POST", "/cards", headers={"sessionid": "value"}),
        RainHttpRequest("POST", "/cards", payload={"amount": 1}),
    ],
)
def test_prepared_request_requires_payload_and_headers(wire_request: RainHttpRequest) -> None:
    with pytest.raises(ValueError, match="exact payload and headers"):
        PreparedRainIssuance.from_request(wire_request)


def test_prepared_request_round_trips_as_defensive_copies() -> None:
    prepared = PreparedRainIssuance.from_request(PREPARED.to_request())
    request = prepared.to_request()
    assert prepared == PREPARED
    assert request.payload == PREPARED.payload
    assert request.headers == PREPARED.headers
    assert request.payload is not PREPARED.payload
    assert request.headers is not PREPARED.headers


async def test_sql_store_loads_none_and_sealed_exact_payload() -> None:
    sealed = seal(SECRET, _encode(PREPARED))
    session = _Session((None, sealed))
    store = SqlPreparedRainIssuanceStore(session, SECRET)  # type: ignore[arg-type]

    assert await store.load("missing") is None
    assert await store.load("issue:1") == PREPARED


async def test_sql_store_persists_before_return_and_fails_without_operation_claim() -> None:
    sealed = seal(SECRET, _encode(PREPARED))
    persisted_session = _Session((sealed,))
    persisted = SqlPreparedRainIssuanceStore(persisted_session, SECRET)  # type: ignore[arg-type]
    assert await persisted.persist_first("issue:1", PREPARED) == PREPARED
    assert persisted_session.executed == 1

    missing = SqlPreparedRainIssuanceStore(_Session((None,)), SECRET)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="no durable issue-card operation claim"):
        await missing.persist_first("issue:missing", PREPARED)


async def test_session_scoped_store_owns_read_and_write_transactions() -> None:
    sealed = seal(SECRET, _encode(PREPARED))
    session = _Session((sealed, sealed))
    store = SessionScopedPreparedRainIssuanceStore(_Sessions(session), SECRET)  # type: ignore[arg-type]

    assert await store.load("issue:1") == PREPARED
    assert await store.persist_first("issue:1", PREPARED) == PREPARED
    assert session.executed == 1
