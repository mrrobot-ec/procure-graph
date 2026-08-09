"""Transactional Rain inbox decisions, monotonic attempts, and retry polling."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import pytest

from procuregraph.application.payment.process_rain_webhook import ProcessRainWebhook
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.application.ports.rain_webhook_verifier import (
    WebhookAttemptTransition,
    WebhookEvent,
)
from procuregraph.application.ports.webhook_inbox import InboxDisposition
from procuregraph.domain.payment.attempt import AttemptStatus
from procuregraph.infrastructure.db.webhook_inbox import (
    PostgresWebhookInbox,
    SqlWebhookAttemptTransitions,
    _deserialize_event,
    _error_detail,
    _serialize_event,
)


class FakeResult:
    def __init__(
        self,
        *,
        scalar: object | None = None,
        row: dict[str, object] | None = None,
        rows: list[dict[str, object]] | None = None,
    ) -> None:
        self.scalar = scalar
        self.row = row
        self.rows = rows or []

    def scalar_one_or_none(self) -> object | None:
        return self.scalar

    def mappings(self) -> FakeResult:
        return self

    def one_or_none(self) -> dict[str, object] | None:
        return self.row

    def one(self) -> dict[str, object]:
        if self.row is None:
            raise AssertionError("expected row")
        return self.row

    def all(self) -> list[dict[str, object]]:
        return self.rows


class FakeSession:
    def __init__(self, results: list[FakeResult]) -> None:
        self.results = results
        self.statements: list[Any] = []

    async def execute(self, statement: Any) -> FakeResult:
        self.statements.append(statement)
        return self.results.pop(0) if self.results else FakeResult()

    async def __aenter__(self) -> FakeSession:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    def begin(self) -> FakeSession:
        return self

    def begin_nested(self) -> FakeSession:
        return self


class FailingProcessor:
    async def apply(self, _event: WebhookEvent, _attempts: object) -> bool:
        raise RuntimeError("temporary failure")


def sessions_for(session: FakeSession):
    return lambda: session


def event(*, transition: bool = False) -> WebhookEvent:
    attempt_transition = None
    if transition:
        attempt_transition = WebhookAttemptTransition("card-1", "auth-1", CardAuthStatus.PENDING)
    return WebhookEvent(
        "wh-1",
        "transaction/created",
        "a" * 64,
        {"raw_body": "{}"},
        attempt_transition,
    )


def stored_row(*, status: str = "received", transition: bool = False) -> dict[str, object]:
    return {
        "event_id": "wh-1",
        "payload_hash": "a" * 64,
        "status": status,
        "payload": _serialize_event(event(transition=transition)),
    }


def attempt_row(status: AttemptStatus) -> dict[str, object]:
    return {
        "id": UUID("00000000-0000-0000-0000-000000000001"),
        "proposal_id": UUID("00000000-0000-0000-0000-000000000002"),
        "mission_id": UUID("00000000-0000-0000-0000-000000000003"),
        "idempotency_key": "attempt-1",
        "status": status.value,
        "rail_ref": None,
    }


@pytest.mark.parametrize(("poll", "batch"), [(0, 1), (1, 0)])
def test_constructor_rejects_nonpositive_poll_parameters(poll: float, batch: int) -> None:
    with pytest.raises(ValueError, match="positive"):
        PostgresWebhookInbox(sessions_for(FakeSession([])), None, poll, batch)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional


async def test_new_event_is_processed_before_the_claim_transaction_commits() -> None:
    session = FakeSession([FakeResult(scalar="wh-1"), FakeResult(), FakeResult()])
    inbox = PostgresWebhookInbox(
        sessions_for(session),
        ProcessRainWebhook(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )

    claim = await inbox.claim(event())

    assert claim.disposition is InboxDisposition.ACCEPTED
    assert len(session.statements) == 3


async def test_without_a_processor_event_stays_received_for_a_future_sweep() -> None:
    session = FakeSession([FakeResult(scalar="wh-1"), FakeResult()])
    inbox = PostgresWebhookInbox(sessions_for(session))  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    assert (await inbox.claim(event())).disposition is InboxDisposition.ACCEPTED
    assert await inbox.sweep_once() == 0


async def test_processed_duplicate_is_a_noop() -> None:
    session = FakeSession([FakeResult(), FakeResult(row=stored_row(status="processed"))])
    inbox = PostgresWebhookInbox(
        sessions_for(session),
        ProcessRainWebhook(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )

    claim = await inbox.claim(event())

    assert claim.disposition is InboxDisposition.DUPLICATE
    assert claim.existing_hash == "a" * 64


async def test_same_id_different_hash_reports_and_records_a_security_incident() -> None:
    row = stored_row(status="processed")
    row["payload_hash"] = "b" * 64
    session = FakeSession([FakeResult(), FakeResult(row=row), FakeResult()])
    inbox = PostgresWebhookInbox(
        sessions_for(session),
        ProcessRainWebhook(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )

    claim = await inbox.claim(event())
    await inbox.record_security_event("wh-1", claim.existing_hash or "", "a" * 64)

    assert claim.disposition is InboxDisposition.HASH_MISMATCH
    assert len(session.statements) == 3


async def test_received_or_failed_event_is_reprocessed() -> None:
    session = FakeSession([FakeResult(), FakeResult(row=stored_row()), FakeResult(), FakeResult()])
    inbox = PostgresWebhookInbox(
        sessions_for(session),
        ProcessRainWebhook(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )

    claim = await inbox.claim(event())

    assert claim.disposition is InboxDisposition.REPROCESS


async def test_processor_failure_is_saved_for_retry() -> None:
    session = FakeSession([FakeResult(scalar="wh-1"), FakeResult(), FakeResult()])
    inbox = PostgresWebhookInbox(
        sessions_for(session),
        FailingProcessor(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )

    claim = await inbox.claim(event())

    assert claim.disposition is InboxDisposition.ACCEPTED
    assert len(session.statements) == 3


async def test_sweep_processes_a_locked_bounded_batch() -> None:
    session = FakeSession([FakeResult(rows=[stored_row()]), FakeResult(), FakeResult()])
    inbox = PostgresWebhookInbox(
        sessions_for(session),
        ProcessRainWebhook(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )

    assert await inbox.sweep_once() == 1


async def test_sweep_leaves_failed_processing_for_the_next_poll() -> None:
    session = FakeSession([FakeResult(rows=[stored_row()]), FakeResult(), FakeResult()])
    inbox = PostgresWebhookInbox(
        sessions_for(session),
        FailingProcessor(),  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )

    assert await inbox.sweep_once() == 0


async def test_retry_sweep_stops_on_signal_and_survives_poll_timeouts() -> None:
    inbox = PostgresWebhookInbox(
        sessions_for(FakeSession([])),
        None,
        poll_interval_seconds=0.001,  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    )
    stop = asyncio.Event()
    task = asyncio.create_task(inbox.run_retry_sweep(stop))
    await asyncio.sleep(0.005)
    stop.set()
    await task

    already_stopped = asyncio.Event()
    already_stopped.set()
    await inbox.run_retry_sweep(already_stopped)


@pytest.mark.parametrize("status", [AttemptStatus.PENDING, AttemptStatus.SUBMITTED])
async def test_attempt_transition_advances_only_early_states(status: AttemptStatus) -> None:
    session = FakeSession([FakeResult(row=attempt_row(status)), FakeResult()])

    assert await SqlWebhookAttemptTransitions(session).nudge_reconciliation("card-1") is True  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    assert len(session.statements) == 3


@pytest.mark.parametrize("status", [AttemptStatus.RECONCILING, AttemptStatus.SETTLEMENT_UNKNOWN])
async def test_attempt_transition_wakes_reconciliation_without_regressing_holds(
    status: AttemptStatus,
) -> None:
    session = FakeSession([FakeResult(row=attempt_row(status))])

    assert await SqlWebhookAttemptTransitions(session).nudge_reconciliation("card-1") is True  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    assert len(session.statements) == 2


async def test_attempt_transition_never_regresses_a_terminal_attempt() -> None:
    session = FakeSession([FakeResult(row=attempt_row(AttemptStatus.CONFIRMED))])

    assert await SqlWebhookAttemptTransitions(session).nudge_reconciliation("card-1") is False  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
    assert len(session.statements) == 1


async def test_attempt_transition_ignores_an_unknown_card() -> None:
    session = FakeSession([FakeResult()])

    assert await SqlWebhookAttemptTransitions(session).nudge_reconciliation("missing") is False  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional


def test_event_storage_round_trips_neutral_transition_data() -> None:
    restored = _deserialize_event(stored_row(transition=True))

    assert restored == event(transition=True)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("bad", "payload must be an object"),
        ({"kind": "kind", "payload": "bad", "attempt_transition": None}, "event payload"),
    ],
)
def test_invalid_stored_payload_fails_closed(payload: object, message: str) -> None:
    row = stored_row()
    row["payload"] = payload

    with pytest.raises(ValueError, match=message):
        _deserialize_event(row)


def test_error_detail_is_typed_and_bounded() -> None:
    detail = _error_detail(RuntimeError("x" * 1_000))

    assert detail.startswith("RuntimeError:")
    assert len(detail) == 500
