"""Real PostgreSQL parity for the IDs checkpointed after payment and verification."""

from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncEngine

from procuregraph.application.ports.outcome_verifications_repository import (
    OutcomeVerificationRecord,
)
from procuregraph.application.ports.provider_response_artifacts import (
    ProviderResponseArtifact,
)
from procuregraph.domain.payment.attempt import PaymentAttempt
from procuregraph.domain.shared.ids import AttemptId

from .test_uow_contract import make_uow, seed_funded_mission, seed_proposal


async def test_durable_artifact_repositories_round_trip_and_miss(
    engine: AsyncEngine,
) -> None:
    mandate, pool, _ = await seed_funded_mission(engine)
    proposal = await seed_proposal(engine, mandate, pool)
    attempt = PaymentAttempt(AttemptId(uuid4()), proposal.id, mandate.id, f"attempt:{proposal.id}")
    attempt.submit()
    response = ProviderResponseArtifact.from_response(
        artifact_id=uuid4(),
        attempt_id=attempt.id,
        external_ref="auth-verified",
        response={"transaction_id": "auth-verified", "note": "exact parse input"},
    )
    verification = OutcomeVerificationRecord(
        id=uuid4(),
        mission_id=mandate.id,
        task_id=proposal.task_id,  # type: ignore[arg-type]  # seeded proposal is task-linked
        attempt_id=attempt.id,
        quality_bp=9_450,
        elapsed_ms=17,
        verdict="pass",
    )

    async with make_uow(engine) as uow:
        await uow.attempts.add(attempt)
        await uow.provider_response_artifacts.add(response)
        await uow.outcome_verifications.add(verification)
        await uow.commit()

    async with make_uow(engine) as uow:
        assert await uow.provider_response_artifacts.get(response.id) == response
        assert await uow.provider_response_artifacts.for_attempt(attempt.id) == response
        assert await uow.provider_response_artifacts.get(uuid4()) is None
        assert await uow.provider_response_artifacts.for_attempt(AttemptId(uuid4())) is None
        assert await uow.outcome_verifications.get(verification.id) == verification
        assert await uow.outcome_verifications.for_attempt(attempt.id) == verification
        assert await uow.outcome_verifications.get(uuid4()) is None
        assert await uow.outcome_verifications.for_attempt(AttemptId(uuid4())) is None
