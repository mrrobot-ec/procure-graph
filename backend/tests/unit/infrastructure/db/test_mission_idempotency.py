"""The create-mission claim: one statement decides, and replays are verbatim."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import pytest

from procuregraph.application.ports.mission_idempotency import (
    MissionClaimDisposition,
    MissionCreationClaim,
)
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db.mission_idempotency import (
    CREATED_STATUS,
    SCOPE,
    SqlMissionIdempotency,
    _disposition,
    _encode,
)

HASH = "a" * 64
OWNER = UUID("00000000-0000-0000-0000-0000000000c1")
INCUMBENT = UUID("00000000-0000-0000-0000-0000000000c2")
RESPONSE = MissionReadModel(
    id=MissionId(UUID("00000000-0000-0000-0000-0000000000a1")),
    objective="process_support_ticket_batch",
    status=MandateStatus.ACTIVE,
    total_budget_minor=2000,
    minimum_quality_bp=9500,
)


class FakeResult:
    def __init__(self, row: dict[str, object] | None) -> None:
        self._row = row

    def mappings(self) -> FakeResult:
        return self

    def one_or_none(self) -> dict[str, object] | None:
        return self._row


class FakeSession:
    def __init__(self, rows: list[dict[str, object] | None]) -> None:
        self.rows = rows
        self.statements: list[Any] = []
        self.parameters: list[Any] = []

    async def execute(self, statement: Any, parameters: Any = None) -> FakeResult:
        self.statements.append(statement)
        self.parameters.append(parameters)
        return FakeResult(self.rows.pop(0) if self.rows else None)

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    def begin(self) -> FakeSession:
        return self


def sessions_for(session: FakeSession):
    return lambda: session


async def test_a_fresh_key_is_claimed() -> None:
    session = FakeSession(
        [
            {
                "status": "in_progress",
                "request_hash": HASH,
                "response": None,
                "owner": OWNER,
                "inserted": True,
            }
        ]
    )
    store = SqlMissionIdempotency(  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        sessions_for(session), owner_factory=lambda: OWNER, lease_seconds=30
    )

    claim = await store.claim("key-1", HASH)

    assert claim.disposition is MissionClaimDisposition.CLAIMED
    assert claim.owner == OWNER
    assert session.parameters[0] == {
        "scope": SCOPE,
        "key": "key-1",
        "request_hash": HASH,
        "owner": OWNER,
        "lease_seconds": 30,
    }


async def test_a_completed_key_replays_the_stored_response_verbatim() -> None:
    stored = json.loads(_encode(RESPONSE))
    session = FakeSession(
        [
            {
                "status": "completed",
                "request_hash": HASH,
                "response": stored,
                "owner": INCUMBENT,
                "inserted": False,
            }
        ]
    )
    store = SqlMissionIdempotency(  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        sessions_for(session), owner_factory=lambda: OWNER
    )

    claim = await store.claim("key-1", HASH)

    assert claim.disposition is MissionClaimDisposition.COMPLETED
    # Verbatim: the body a replay returns is the one that was stored, not one
    # re-derived through a serializer that may since have changed.
    assert claim.response == RESPONSE


async def test_a_concurrent_loser_reads_the_winner_and_reports_in_progress() -> None:
    session = FakeSession(
        [
            None,
            {
                "status": "in_progress",
                "request_hash": HASH,
                "response": None,
                "owner": INCUMBENT,
                "inserted": False,
            },
        ]
    )
    store = SqlMissionIdempotency(  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        sessions_for(session), owner_factory=lambda: OWNER
    )

    claim = await store.claim("key-1", HASH)

    assert claim.disposition is MissionClaimDisposition.IN_PROGRESS
    assert len(session.statements) == 2


async def test_a_reused_key_with_a_different_request_is_a_fingerprint_mismatch() -> None:
    session = FakeSession(
        [
            {
                "status": "in_progress",
                "request_hash": "b" * 64,
                "response": None,
                "owner": INCUMBENT,
                "inserted": False,
            }
        ]
    )
    store = SqlMissionIdempotency(  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        sessions_for(session), owner_factory=lambda: OWNER
    )

    claim = await store.claim("key-1", HASH)

    assert claim.disposition is MissionClaimDisposition.FINGERPRINT_MISMATCH


async def test_a_vanished_row_fails_loudly() -> None:
    store = SqlMissionIdempotency(sessions_for(FakeSession([None, None])))  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    with pytest.raises(RuntimeError, match="disappeared"):
        await store.claim("key-1", HASH)


async def test_complete_stores_the_status_and_the_body() -> None:
    session = FakeSession([])
    store = SqlMissionIdempotency(sessions_for(session))  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    await store.complete("key-1", HASH, OWNER, RESPONSE)

    assert session.parameters[0]["http_status"] == CREATED_STATUS
    assert session.parameters[0]["owner"] == OWNER
    assert json.loads(session.parameters[0]["response"])["objective"] == RESPONSE.objective


async def test_fail_marks_the_claim_retryable() -> None:
    session = FakeSession([])
    store = SqlMissionIdempotency(sessions_for(session))  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    await store.fail("key-1", HASH, OWNER)

    assert session.parameters[0] == {
        "scope": SCOPE,
        "key": "key-1",
        "request_hash": HASH,
        "owner": OWNER,
    }


def test_a_completed_row_without_a_body_decodes_to_none() -> None:
    claim = _disposition(
        {
            "status": "completed",
            "request_hash": HASH,
            "response": None,
            "owner": INCUMBENT,
            "inserted": False,
        },
        HASH,
        OWNER,
    )

    assert claim.response is None


async def test_an_expired_lease_is_reclaimed_by_a_new_owner() -> None:
    session = FakeSession(
        [
            {
                "status": "in_progress",
                "request_hash": HASH,
                "response": None,
                "owner": OWNER,
                "inserted": False,
            }
        ]
    )
    store = SqlMissionIdempotency(  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        sessions_for(session), owner_factory=lambda: OWNER
    )

    claim = await store.claim("key-1", HASH)

    assert claim == MissionCreationClaim(MissionClaimDisposition.CLAIMED, owner=OWNER)
