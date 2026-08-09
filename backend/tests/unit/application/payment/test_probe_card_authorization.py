"""Durable active and retired card proof sequencing."""

import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest

from procuregraph.application.payment.probe_card_authorization import (
    CardProbeConfigurationError,
    CardProbeVerificationError,
    ProbeCardAuthorization,
)
from procuregraph.application.ports.card_authorization import (
    CardAuthorizationRequest,
    CardAuthorizationResult,
)
from procuregraph.application.ports.card_probe_repository import (
    ACTIVE_SCOPE_PROBE,
    RETIRED_CARD_PROBE,
    CardProbeContext,
    CardProbeTarget,
)
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.domain.shared.money import Money

MISSION = MissionId(UUID(int=1))
PAYMENT = PaymentId(UUID(int=2))
AMOUNT = Money(1200, "USD")


class _Authorizer:
    def __init__(self, result: CardAuthorizationResult) -> None:
        self.result = result
        self.requests: list[CardAuthorizationRequest] = []

    async def authorize(self, request: CardAuthorizationRequest) -> CardAuthorizationResult:
        self.requests.append(request)
        await asyncio.sleep(0)
        return self.result


class _ProbeRepository:
    def __init__(self, phase: str = ACTIVE_SCOPE_PROBE) -> None:
        self.target = CardProbeTarget(
            CardProbeContext(MISSION, PAYMENT),
            phase,
            "card-1",
            "giftcardhub" if phase == ACTIVE_SCOPE_PROBE else "legacybatch",
            AMOUNT,
        )
        self.claimed = False
        self.completed: list[CardAuthorizationResult] = []
        self.checkout: list[CardAuthorizationResult] = []
        self.enabled = True

    async def pending_active(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> CardProbeTarget | None:
        assert (card_ref, merchant_id, amount) == ("card-1", "giftcardhub", AMOUNT)
        return self.target if self.enabled else None

    async def pending_retired(self, mission_id: MissionId) -> CardProbeTarget | None:
        assert mission_id == MISSION
        return self.target if self.enabled else None

    async def claim(self, target: CardProbeTarget) -> object | None:
        assert target is self.target
        if self.claimed:
            return None
        self.claimed = True
        return SimpleNamespace(idempotency_key=f"probe:{target.phase}:{PAYMENT}")

    async def complete(
        self,
        target: CardProbeTarget,
        result: CardAuthorizationResult,
        operation: object,
    ) -> None:
        del target, operation
        self.completed.append(result)

    async def record_checkout(
        self,
        card_ref: str,
        merchant_id: str,
        amount: Money,
        result: CardAuthorizationResult,
    ) -> None:
        assert (card_ref, merchant_id, amount) == ("card-1", "legacybatch", AMOUNT)
        self.checkout.append(result)


async def test_concurrent_probe_callers_produce_one_authorization() -> None:
    repository = _ProbeRepository()
    authorizer = _Authorizer(CardAuthorizationResult(False, "probe-1", "blocked_mcc"))
    use_case = ProbeCardAuthorization(  # type: ignore[arg-type]
        authorizer, repository, "giftcardhub"
    )

    results = await asyncio.gather(
        use_case.probe_scope("card-1", AMOUNT),
        use_case.probe_scope("card-1", AMOUNT),
    )

    assert results.count(authorizer.result) == 1
    assert results.count(None) == 1
    assert len(authorizer.requests) == 1
    assert authorizer.requests[0].idempotency_key == f"probe:{ACTIVE_SCOPE_PROBE}:{PAYMENT}"
    assert repository.completed == [authorizer.result]


async def test_retirement_proof_records_decline_and_fails_on_approval() -> None:
    declined_repository = _ProbeRepository(RETIRED_CARD_PROBE)
    declined = _Authorizer(CardAuthorizationResult(False, None, "card_inactive"))
    proof = ProbeCardAuthorization(declined, declined_repository, "giftcardhub")  # type: ignore[arg-type]
    assert await proof.prove_retirement(MISSION)
    assert declined_repository.completed == [declined.result]

    approved_repository = _ProbeRepository(RETIRED_CARD_PROBE)
    approved = _Authorizer(CardAuthorizationResult(True, "bad-auth", None))
    unsafe = ProbeCardAuthorization(approved, approved_repository, "giftcardhub")  # type: ignore[arg-type]
    with pytest.raises(CardProbeVerificationError, match="unexpectedly authorized"):
        await unsafe.prove_retirement(MISSION)
    assert approved_repository.completed == [approved.result]


async def test_no_pending_proof_and_missing_fixture_are_explicit() -> None:
    repository = _ProbeRepository(RETIRED_CARD_PROBE)
    repository.enabled = False
    authorizer = _Authorizer(CardAuthorizationResult(False, None, "unused"))
    proof = ProbeCardAuthorization(authorizer, repository, "giftcardhub")  # type: ignore[arg-type]
    assert await proof.prove_retirement(MISSION)
    assert await proof.probe_scope("card-1", AMOUNT) is None

    missing = ProbeCardAuthorization(authorizer, repository, "")  # type: ignore[arg-type]
    with pytest.raises(CardProbeConfigurationError, match="mismatch merchant"):
        await missing.probe_scope("card-1", AMOUNT)

    claimed = _ProbeRepository(RETIRED_CARD_PROBE)
    claimed.claimed = True
    replay = ProbeCardAuthorization(authorizer, claimed, "giftcardhub")  # type: ignore[arg-type]
    assert await replay.prove_retirement(MISSION)
    assert authorizer.requests == []


async def test_checkout_raw_response_is_recorded_but_plain_mock_result_is_not() -> None:
    repository = _ProbeRepository()
    raw = CardAuthorizationResult(
        True,
        "auth-1",
        None,
        raw_authorization='{"status":"authorized"}',
        raw_settlement='{"status":"settled"}',
    )
    use_case = ProbeCardAuthorization(_Authorizer(raw), repository, "giftcardhub")  # type: ignore[arg-type]
    request = CardAuthorizationRequest("card-1", "legacybatch", AMOUNT, "attempt:1")
    assert await use_case.authorize(request) == raw
    assert repository.checkout == [raw]

    plain = CardAuthorizationResult(True, "auth-2", None)
    quiet_repository = _ProbeRepository()
    quiet = ProbeCardAuthorization(_Authorizer(plain), quiet_repository, "giftcardhub")  # type: ignore[arg-type]
    assert await quiet.authorize(request) == plain
    assert quiet_repository.checkout == []
