"""Repository-surface contract beyond the financial concurrency recipes."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from procuregraph.application.ports.records import (
    AuditionEvidence,
    EvalReport,
    GrantReservation,
    PolicyEvaluation,
    ProcurementTask,
    RailOperation,
    RailOperationType,
    ReconciliationCase,
    TaskKind,
    TaskStatus,
)
from procuregraph.domain.agents.definition import AgentDefinition
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.prompt_version import PromptVersion
from procuregraph.domain.payment.attempt import PaymentAttempt
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import Credential
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.policy.verdict import RuleResult, VerdictDecision
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import (
    AgentId,
    AttemptId,
    CredentialId,
    GrantId,
    MissionId,
    OfferId,
    PaymentId,
    PoolId,
    PromptVersionId,
    ProviderId,
    TaskId,
)
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints

from .test_uow_contract import make_uow, seed_funded_mission, seed_proposal

NOW = datetime(2026, 8, 4, 12, tzinfo=UTC)


async def test_every_repository_intent_has_real_postgres_parity(  # noqa: PLR0915 - full SQL parity inventory is intentionally one transaction flow
    engine: AsyncEngine,
) -> None:
    mandate, pool, _ = await seed_funded_mission(engine)
    proposal = await seed_proposal(engine, mandate, pool, amount=100)
    agent = AgentDefinition(AgentId(uuid4()), f"agent-{uuid4()}", "buyer")
    prompt = PromptVersion(
        PromptVersionId(uuid4()), agent.id, 1, "prompt", "content-hash", "boilerplate-hash"
    )
    mission_grant = SpendGrant(
        GrantId(uuid4()), agent.id, mandate.id, Money(500, "USD"), "owner", Money(900, "USD")
    )
    org_grant = SpendGrant(GrantId(uuid4()), agent.id, None, Money(300, "USD"), "owner")
    attempt = PaymentAttempt(AttemptId(uuid4()), proposal.id, mandate.id, f"attempt:{uuid4()}")
    attempt.submit()
    credential = Credential(
        CredentialId(uuid4()),
        proposal.id,
        CardScope(proposal.provider_id, Money(100, "USD"), 20),
    )
    reservation = GrantReservation(uuid4(), mission_grant.id, proposal.id, Money(100, "USD"))
    evaluation = PolicyEvaluation(
        uuid4(),
        proposal.id,
        proposal.version,
        "v1",
        "policy-hash",
        "input-hash",
        VerdictDecision.ALLOW,
        None,
        (),
        (RuleResult.ok("within-envelope"),),
    )
    operation = RailOperation(
        uuid4(),
        Rail.X402,
        RailOperationType.SUBMIT_PAYMENT,
        proposal.id,
        f"operation:{uuid4()}",
        "digest",
        attempt_id=attempt.id,
    )
    case = ReconciliationCase(uuid4(), attempt.id, "settlement unknown")

    async with make_uow(engine) as uow:
        await uow.agents.add(agent)
        await uow.prompt_versions.add(prompt)
        await uow.grants.add(mission_grant)
        await uow.grants.add(org_grant)
        await uow.attempts.add(attempt)
        await uow.credentials.add(credential)
        await uow.grants.add_reservation(reservation)
        await uow.proposals.append_policy_evaluation(evaluation)
        await uow.rail_operations.add(operation)
        await uow.reconciliation_cases.open(case)
        await uow.commit()

    audition_task = ProcurementTask(
        TaskId(uuid4()), mandate.id, TaskKind.AUDITION, proposal.provider_id
    )
    audition = AuditionEvidence(
        uuid4(),
        mandate.id,
        audition_task.id,
        proposal.provider_id,
        proposal.offer_id,  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        EvidenceClass.MEASURED_TRIAL,
        BasisPoints(9_100),
        15,
        Money(5, "USD"),
        attempt.id,
        ("sample",),
    )
    async with make_uow(engine) as uow:
        await uow.tasks.add(audition_task)
        await uow.auditions.add(audition)
        await uow.commit()

    async with make_uow(engine) as uow:
        assert await uow.mandates.get(mandate.id) == mandate
        assert await uow.mandates.get(MissionId(uuid4())) is None
        with pytest.raises(KeyError):
            await uow.mandates.get_for_update(MissionId(uuid4()))

        assert (await uow.pools.funding_account(mandate.id)).mission_id == mandate.id
        with pytest.raises(KeyError):
            await uow.pools.funding_account(MissionId(uuid4()))
        assert (await uow.pools.get_for_update(pool.id)).id == pool.id
        with pytest.raises(KeyError):
            await uow.pools.get_for_update(PoolId(uuid4()))
        assert await uow.pools.with_accounts_locked(MissionId(uuid4())) == ()

        assert await uow.proposals.evaluations_for(proposal.id) == (evaluation,)
        assert await uow.proposals.get(proposal.id) == proposal
        assert await uow.proposals.get(PaymentId(uuid4())) is None
        with pytest.raises(KeyError):
            await uow.proposals.get_for_update(PaymentId(uuid4()))

        assert await uow.attempts.by_idempotency_key(attempt.idempotency_key) == attempt
        assert await uow.attempts.by_idempotency_key("absent") is None
        assert await uow.attempts.get(attempt.id) == attempt
        with pytest.raises(KeyError):
            await uow.attempts.get(AttemptId(uuid4()))
        stored_attempt = await uow.attempts.get_for_update(attempt.id)
        stored_attempt.begin_reconciliation()
        with pytest.raises(KeyError):
            await uow.attempts.get_for_update(AttemptId(uuid4()))

        stored_credential = await uow.credentials.for_proposal(proposal.id)
        assert stored_credential is not None
        stored_credential.lock()
        assert await uow.credentials.for_proposal(PaymentId(uuid4())) is None

        offer = await uow.offers.get(proposal.offer_id)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        assert await uow.offers.for_mission(mandate.id) == (offer,)
        assert await uow.offers.selected_for_mission(mandate.id) is None
        await uow.offers.mark_selected(mandate.id, offer.id)
        assert await uow.offers.selected_for_mission(mandate.id) == offer
        with pytest.raises(KeyError):
            await uow.offers.get(OfferId(uuid4()))

        assert await uow.auditions.for_mission(mandate.id) == (audition,)
        assert await uow.tasks.get(audition_task.id) == audition_task
        assert await uow.tasks.purchase_task(mandate.id) is not None
        assert await uow.tasks.audition_task_for(mandate.id, proposal.provider_id) == audition_task
        assert await uow.tasks.audition_task_for(mandate.id, ProviderId("none")) is None
        await uow.tasks.update_status(audition_task.id, TaskStatus.DONE)
        with pytest.raises(KeyError):
            await uow.tasks.get(TaskId(uuid4()))

        stored_grant = await uow.grants.mission_grant_for_update(agent.id, mandate.id)
        assert stored_grant == mission_grant
        assert await uow.grants.org_grant_for_update(agent.id) == org_grant
        assert await uow.grants.mission_grant_for_update(agent.id, MissionId(uuid4())) is None
        stored_reservation = await uow.grants.reservation_for_proposal(proposal.id)
        assert stored_reservation == reservation
        assert await uow.grants.reservation_for_proposal(PaymentId(uuid4())) is None
        assert await uow.grants.reserved_total(mission_grant.id) == Money(100, "USD")
        assert stored_grant is not None
        stored_grant.revoke(NOW)
        assert stored_reservation is not None
        stored_reservation.status = type(stored_reservation.status).COMMITTED

        assert await uow.agents.get(agent.id) == agent
        assert await uow.agents.by_name(agent.name) == agent
        assert await uow.agents.by_name("absent") is None
        stored_agent = await uow.agents.get_for_update(agent.id)
        stored_agent.begin_evaluation()
        with pytest.raises(KeyError):
            await uow.agents.get(AgentId(uuid4()))

        assert await uow.prompt_versions.get(prompt.id) == prompt
        assert await uow.prompt_versions.latest_version(agent.id) == 1
        assert await uow.prompt_versions.latest_version(AgentId(uuid4())) == 0
        assert await uow.prompt_versions.eval_report(prompt.id) is None
        report = EvalReport({"accuracy": 1.0}, 3, 3)
        await uow.prompt_versions.save_eval_report(prompt.id, report)
        assert await uow.prompt_versions.eval_report(prompt.id) == report
        with pytest.raises(RuntimeError, match="already"):
            await uow.prompt_versions.save_eval_report(prompt.id, report)
        await uow.prompt_versions.replace(prompt.gate(NOW))
        with pytest.raises(KeyError):
            await uow.prompt_versions.get(PromptVersionId(uuid4()))

        assert (await uow.ledger_head.head(mandate.id)).last_seq == 1
        assert (await uow.ledger_head.head(MissionId(uuid4()))).last_seq == 0

        assert (
            await uow.rail_operations.by_key(
                Rail.X402, operation.operation_type, operation.idempotency_key
            )
            == operation
        )
        assert (
            await uow.rail_operations.by_key(Rail.X402, operation.operation_type, "absent") is None
        )
        assert (await uow.rail_operations.by_id(operation.id)).id == operation.id  # type: ignore[union-attr]
        assert await uow.rail_operations.by_id(uuid4()) is None
        takeover_owner = uuid4()
        assert await uow.rail_operations.try_take_over(
            operation.id, takeover_owner, datetime.now(UTC) + timedelta(minutes=1)
        )
        assert not await uow.rail_operations.try_take_over(
            operation.id, uuid4(), datetime.now(UTC) + timedelta(minutes=1)
        )
        await uow.rail_operations.complete(operation.id, "tx-hash")
        await uow.rail_operations.fail(operation.id, "reverted")
        # An ambiguous rail outcome is held, never resolved by assumption.
        await uow.rail_operations.mark_unknown(operation.id, "issuance_unknown")

        assert await uow.reconciliation_cases.for_attempt(attempt.id) == case
        assert await uow.reconciliation_cases.for_attempt(AttemptId(uuid4())) is None
        await uow.commit()

    async with make_uow(engine) as uow:
        assert (await uow.attempts.get_for_update(attempt.id)).status.value == "reconciling"
        stored = await uow.credentials.for_proposal(proposal.id)
        assert stored is not None and stored.state.value == "locked"
        await uow.rollback()

    with pytest.raises(RuntimeError, match="entered"):
        await make_uow(engine).rollback()
