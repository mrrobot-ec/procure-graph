"""SQL-backed probe repository orchestration and failure ordering."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from procuregraph.application.ports.card_authorization import CardAuthorizationResult
from procuregraph.application.ports.card_probe_repository import (
    ACTIVE_SCOPE_PROBE,
    RETIRED_CARD_PROBE,
    CardProbeContext,
    CardProbeInProgressError,
    CardProbeTarget,
)
from procuregraph.application.ports.rail_operations import (
    RailOperation,
    RailOperationStatus,
    RailOperationType,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db import card_probe_repository as module
from procuregraph.infrastructure.db.card_probe_repository import (
    CARD_AUTHORIZATION_PROBED,
    CardProbePersistenceError,
    SqlCardProbeRepository,
)

NOW = datetime(2026, 8, 8, tzinfo=UTC)
MISSION = MissionId(UUID(int=1))
PAYMENT = PaymentId(UUID(int=2))
CONTEXT = CardProbeContext(MISSION, PAYMENT)
TARGET = CardProbeTarget(CONTEXT, ACTIVE_SCOPE_PROBE, "card-1", "giftcardhub", Money(1200, "USD"))


class _Transaction:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *args: object) -> None:
        del args


class _Session:
    scalar_result: object = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args: object) -> None:
        del args

    def begin(self) -> _Transaction:
        return _Transaction()

    async def execute(self, statement: object) -> SimpleNamespace:
        del statement
        return SimpleNamespace(one_or_none=lambda: None)

    async def scalar(self, statement: object) -> object:
        del statement
        return self.scalar_result


class _Sessions:
    def __init__(self) -> None:
        self.session = _Session()

    def __call__(self) -> _Session:
        return self.session


class _Clock:
    def now(self) -> datetime:
        return NOW


class _Operations:
    def __init__(self, existing: RailOperation | None = None, *, take_over: bool = False) -> None:
        self.existing = existing
        self.take_over = take_over
        self.added: list[RailOperation] = []
        self.completed: list[tuple[UUID, str | None, dict[str, object] | None]] = []

    async def by_key(self, *args: object) -> RailOperation | None:
        del args
        return self.existing

    async def try_take_over(self, *args: object) -> bool:
        del args
        return self.take_over

    async def add(self, operation: RailOperation) -> None:
        self.added.append(operation)

    async def complete(
        self,
        operation_id: UUID,
        external_ref: str | None,
        response_redacted: dict[str, object] | None = None,
    ) -> None:
        self.completed.append((operation_id, external_ref, response_redacted))


def _repository() -> SqlCardProbeRepository:
    return SqlCardProbeRepository(_Sessions(), _Clock())  # type: ignore[arg-type]


def _operation(status: RailOperationStatus, *, live: bool = False) -> RailOperation:
    return RailOperation(
        UUID(int=3),
        Rail.RAIN_CARD,
        RailOperationType.PROBE_AUTHORIZATION,
        PAYMENT,
        f"probe:{ACTIVE_SCOPE_PROBE}:{PAYMENT}",
        "digest",
        status=status,
        owner=UUID(int=9),
        lease_expires_at=NOW + timedelta(seconds=10) if live else NOW - timedelta(seconds=1),
    )


async def test_pending_active_returns_only_a_requested_unrecorded_exact_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository()
    monkeypatch.setattr(repository, "_locate_card", AsyncMock(return_value=(CONTEXT, "card-1")))
    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[True, False]))
    assert await repository.pending_active("card-1", "giftcardhub", Money(1200, "USD")) == TARGET

    monkeypatch.setattr(repository, "_locate_card", AsyncMock(return_value=None))
    assert await repository.pending_active("missing", "giftcardhub", Money(1200, "USD")) is None

    monkeypatch.setattr(repository, "_locate_card", AsyncMock(return_value=(CONTEXT, "card-1")))
    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[False, False]))
    assert await repository.pending_active("card-1", "giftcardhub", Money(1200, "USD")) is None
    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[True, True]))
    assert await repository.pending_active("card-1", "giftcardhub", Money(1200, "USD")) is None


async def test_pending_retired_fails_closed_until_every_durable_prerequisite_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository()
    monkeypatch.setattr(repository, "_event_exists", AsyncMock(return_value=False))
    assert await repository.pending_retired(MISSION) is None

    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[True, True]))
    assert await repository.pending_retired(MISSION) is None

    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[True, False, False]))
    with pytest.raises(CardProbePersistenceError, match="before credential retirement"):
        await repository.pending_retired(MISSION)

    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[True, False, True]))
    monkeypatch.setattr(repository, "_locate_card", AsyncMock(return_value=None))
    with pytest.raises(CardProbePersistenceError, match="no durable issued card"):
        await repository.pending_retired(MISSION)

    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[True, False, True]))
    monkeypatch.setattr(repository, "_locate_card", AsyncMock(return_value=(CONTEXT, "card-1")))
    monkeypatch.setattr(repository, "_settled_payment", AsyncMock(return_value=None))
    with pytest.raises(CardProbePersistenceError, match="no settled Rain payment"):
        await repository.pending_retired(MISSION)

    monkeypatch.setattr(repository, "_event_exists", AsyncMock(side_effect=[True, False, True]))
    monkeypatch.setattr(
        repository,
        "_settled_payment",
        AsyncMock(return_value={"provider_id": "legacybatch", "amount_minor": 1200}),
    )
    assert await repository.pending_retired(MISSION) == CardProbeTarget(
        CONTEXT, RETIRED_CARD_PROBE, "card-1", "legacybatch", Money(1200, "USD")
    )


async def test_claim_is_committed_as_one_unique_exact_operation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    operations = _Operations()
    monkeypatch.setattr(module, "SqlRailOperationsRepository", lambda _session: operations)
    claimed = await _repository().claim(TARGET)

    assert claimed is operations.added[0]
    assert claimed is not None
    assert claimed.operation_type is RailOperationType.PROBE_AUTHORIZATION
    assert claimed.idempotency_key == f"probe:{ACTIVE_SCOPE_PROBE}:{PAYMENT}"
    assert claimed.recovery_payload == {
        "mission_id": str(MISSION),
        "payment_id": str(PAYMENT),
        "card_ref": "card-1",
        "merchant_id": "giftcardhub",
        "amount_minor": 1200,
        "currency": "USD",
        "phase": ACTIVE_SCOPE_PROBE,
    }


@pytest.mark.parametrize(
    ("existing", "take_over", "expected"),
    [
        (_operation(RailOperationStatus.SUCCEEDED), False, "done"),
        (_operation(RailOperationStatus.IN_PROGRESS, live=True), False, "busy"),
        (_operation(RailOperationStatus.UNKNOWN), True, "resumed"),
    ],
)
async def test_claim_handles_completed_concurrent_and_expired_operations(
    monkeypatch: pytest.MonkeyPatch,
    existing: RailOperation,
    take_over: bool,
    expected: str,
) -> None:
    operations = _Operations(existing, take_over=take_over)
    monkeypatch.setattr(module, "SqlRailOperationsRepository", lambda _session: operations)
    if expected == "busy":
        with pytest.raises(CardProbeInProgressError, match="already in progress"):
            await _repository().claim(TARGET)
    else:
        result = await _repository().claim(TARGET)
        assert result is (None if expected == "done" else existing)


async def test_completion_atomically_records_raw_proof_and_scope_exhaustion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    operations = _Operations()
    appended: list[object] = []
    ledger = SimpleNamespace(
        append=AsyncMock(side_effect=lambda _mission, draft: appended.append(draft))
    )
    monkeypatch.setattr(module, "SqlRailOperationsRepository", lambda _session: operations)
    monkeypatch.setattr(module, "SqlLedgerHeadRepository", lambda _session: ledger)
    target = CardProbeTarget(
        CONTEXT, RETIRED_CARD_PROBE, "card-1", "legacybatch", Money(1200, "USD")
    )
    operation = _operation(RailOperationStatus.IN_PROGRESS)
    result = CardAuthorizationResult(
        False, None, "card_inactive", raw_authorization='{"message":"inactive"}'
    )

    await _repository().complete(target, result, operation)

    assert [draft.event_type for draft in appended] == [
        CARD_AUTHORIZATION_PROBED,
        "credential.scope_exhausted",
    ]
    assert operations.completed == [
        (
            operation.id,
            None,
            {"approved": False, "declined_reason": "card_inactive"},
        )
    ]


async def test_checkout_record_is_ignored_without_card_and_appended_when_located(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository()
    result = CardAuthorizationResult(True, "auth-1", None, "raw-auth", "raw-settle")
    append = AsyncMock()
    monkeypatch.setattr(repository, "_append_all", append)
    monkeypatch.setattr(repository, "_locate_card", AsyncMock(return_value=None))
    await repository.record_checkout("missing", "legacybatch", Money(1200, "USD"), result)
    append.assert_not_awaited()

    monkeypatch.setattr(repository, "_locate_card", AsyncMock(return_value=(CONTEXT, "card-1")))
    await repository.record_checkout("card-1", "legacybatch", Money(1200, "USD"), result)
    append.assert_awaited_once()


async def test_settled_payment_returns_the_latest_matching_payload() -> None:
    repository = _repository()
    repository._sessions.session.scalar_result = {  # type: ignore[attr-defined]
        "provider_id": "legacybatch",
        "amount_minor": 1200,
    }
    assert await repository._settled_payment(CONTEXT) == {
        "provider_id": "legacybatch",
        "amount_minor": 1200,
    }
