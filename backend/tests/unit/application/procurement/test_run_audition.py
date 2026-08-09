"""run_audition: paid production and free trial paths, every typed failure mode."""

import dataclasses

import pytest

from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    InvocationFailure,
)
from procuregraph.application.ports.records import TaskKind, TaskStatus
from procuregraph.application.ports.x402_payment import PaymentFailure, Receipt
from procuregraph.application.procurement.run_audition import (
    AuditionFailure,
    AuditionSuccess,
    RunAudition,
    RunAuditionCommand,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import (
    EXACTFLOW_OFFER,
    LEGACYBATCH_OFFER,
    MISSION,
)
from tests.unit.application.fakes import (
    FakeAuditionRunner,
    FakeHiddenSets,
    FakeX402Payment,
    FixedClock,
    SequentialIds,
    Stores,
    uow_factory,
)

ANSWER_KEY = {f"ticket-{index:03}": "billing" for index in range(100)}


def predicted_labels(correct: int) -> dict[str, str]:
    return {
        ticket_id: "billing" if index < correct else "bug"
        for index, ticket_id in enumerate(ANSWER_KEY)
    }


def predictions(correct: int) -> dict[str, object]:
    return {
        "results": [
            {"ticket_id": ticket_id, "label": label}
            for ticket_id, label in predicted_labels(correct).items()
        ]
    }


MEASURED_PAYLOAD = predictions(98)


def make_handler(stores: Stores) -> tuple[RunAudition, FakeX402Payment, FakeAuditionRunner]:
    x402 = FakeX402Payment(
        stores, outcome=Receipt(amount=Money(5, "USD"), tx_hash="0xa", payload=MEASURED_PAYLOAD)
    )
    runner = FakeAuditionRunner(stores)
    runner.outcome = AuditionLabels(labels=predicted_labels(96), latency_ms=1200)
    handler = RunAudition(
        uow=uow_factory(stores),
        x402=x402,
        runner=runner,
        hidden_sets=FakeHiddenSets({"audition-set-v1": ANSWER_KEY}),
        ids=SequentialIds(),
        clock=FixedClock(),
    )
    return handler, x402, runner


def production_command() -> RunAuditionCommand:
    return RunAuditionCommand(
        mission_id=MISSION,
        offer_id=EXACTFLOW_OFFER,
        dataset_ref="audition-set-v1",
    )


def trial_command() -> RunAuditionCommand:
    return RunAuditionCommand(
        mission_id=MISSION,
        offer_id=LEGACYBATCH_OFFER,
        dataset_ref="audition-set-v1",
    )


class TestProductionPath:
    @pytest.mark.usefixtures("mission")
    async def test_a_paid_audition_records_measured_production_evidence(
        self, stores: Stores
    ) -> None:
        handler, x402, _ = make_handler(stores)
        result = await handler.execute(production_command())
        assert isinstance(result, AuditionSuccess)
        assert result.quality.value == 9800
        assert result.cost == Money(5, "USD")
        (evidence,) = stores.auditions
        assert evidence.evidence_class is EvidenceClass.MEASURED_PRODUCTION
        assert evidence.raw_samples[-1] == "graded 98/100 correct"
        (task,) = [t for t in stores.tasks.values() if t.kind is TaskKind.AUDITION]
        assert task.status is TaskStatus.DONE
        ((request, key),) = [x402.requests[-1]]
        assert key == f"audition:{task.id}"
        assert request.max_amount == Money(5, "USD")
        items = request.body["items"]
        assert isinstance(items, list)
        assert len(items) == 100
        assert "expected_label" not in str(request.body)
        assert "audition.completed" in stores.ledger_types(MISSION)

    @pytest.mark.usefixtures("mission")
    async def test_a_payment_failure_is_typed_with_payment_consumed(self, stores: Stores) -> None:
        handler, x402, _ = make_handler(stores)
        x402.outcome = PaymentFailure(
            stage="settle", reason="timeout", retryable=True, payment_consumed=True
        )
        result = await handler.execute(production_command())
        assert isinstance(result, AuditionFailure)
        assert result.stage == "settle"
        assert result.retryable
        assert result.payment_consumed
        assert stores.auditions == []
        (task,) = [t for t in stores.tasks.values() if t.kind is TaskKind.AUDITION]
        assert task.status is TaskStatus.FAILED
        assert "audition.failed" in stores.ledger_types(MISSION)

    @pytest.mark.usefixtures("mission")
    async def test_a_malformed_measurement_fails_at_the_measure_stage(self, stores: Stores) -> None:
        handler, x402, _ = make_handler(stores)
        x402.outcome = Receipt(
            amount=Money(5, "USD"), tx_hash="0xa", payload={"quality_bp": "high"}
        )
        result = await handler.execute(production_command())
        assert isinstance(result, AuditionFailure)
        assert result.stage == "measure"
        assert result.payment_consumed

    @pytest.mark.usefixtures("mission")
    async def test_provider_claimed_score_and_latency_are_ignored(self, stores: Stores) -> None:
        handler, x402, _ = make_handler(stores)
        x402.outcome = Receipt(
            amount=Money(5, "USD"),
            tx_hash="0xa",
            payload={**predictions(97), "quality_bp": 1, "latency_ms": 999_999},
        )
        result = await handler.execute(production_command())
        assert isinstance(result, AuditionSuccess)
        assert result.quality.value == 9700
        assert stores.auditions[0].latency_ms == 0

    @pytest.mark.usefixtures("mission")
    async def test_a_paid_audition_replay_does_not_post_money_twice(self, stores: Stores) -> None:
        handler, _, _ = make_handler(stores)
        await handler.execute(production_command())
        journal_count = len(stores.journals)

        await handler.execute(production_command())

        assert len(stores.journals) == journal_count

    @pytest.mark.usefixtures("mission")
    async def test_a_lower_challenge_releases_the_unused_ceiling(self, stores: Stores) -> None:
        handler, x402, _ = make_handler(stores)
        x402.outcome = Receipt(amount=Money(4, "USD"), tx_hash="0xa", payload=MEASURED_PAYLOAD)

        result = await handler.execute(production_command())

        assert isinstance(result, AuditionSuccess)
        releases = [entry for entry in stores.journals if entry.reason.value == "release"]
        assert releases[-1].lines[0].amount == Money(1, "USD")


class TestTrialPath:
    @pytest.mark.usefixtures("mission")
    async def test_a_trial_audition_costs_nothing_and_uses_the_trial_endpoint(
        self, stores: Stores
    ) -> None:
        handler, _, runner = make_handler(stores)
        result = await handler.execute(trial_command())
        assert isinstance(result, AuditionSuccess)
        assert result.cost == Money(0, "USD")
        (evidence,) = stores.auditions
        assert evidence.evidence_class is EvidenceClass.MEASURED_TRIAL
        assert runner.runs[0].endpoint_url == "https://legacybatch.example/trial"

    @pytest.mark.usefixtures("mission")
    async def test_an_offer_without_a_trial_endpoint_fails_closed_before_invocation(
        self, stores: Stores
    ) -> None:
        offer = stores.offers[LEGACYBATCH_OFFER]
        stores.offers[LEGACYBATCH_OFFER] = dataclasses.replace(offer, trial_endpoint_url=None)
        handler, _, runner = make_handler(stores)
        with pytest.raises(RuntimeError, match="no auditable endpoint"):
            await handler.execute(trial_command())
        assert runner.runs == []

    @pytest.mark.usefixtures("mission")
    async def test_a_trial_invocation_failure_never_consumed_a_payment(
        self, stores: Stores
    ) -> None:
        handler, _, runner = make_handler(stores)
        runner.outcome = InvocationFailure(stage="invoke", reason="timeout", retryable=True)
        result = await handler.execute(trial_command())
        assert isinstance(result, AuditionFailure)
        assert result.payment_consumed is False


class TestTaskReuse:
    @pytest.mark.usefixtures("mission")
    async def test_a_retry_reuses_the_same_audition_task(self, stores: Stores) -> None:
        handler, _, runner = make_handler(stores)
        runner.outcome = InvocationFailure(stage="invoke", reason="timeout", retryable=True)
        await handler.execute(trial_command())
        runner.outcome = AuditionLabels(labels=predicted_labels(96), latency_ms=1200)
        result = await handler.execute(trial_command())
        assert isinstance(result, AuditionSuccess)
        audition_tasks = [t for t in stores.tasks.values() if t.kind is TaskKind.AUDITION]
        assert len(audition_tasks) == 1
        assert audition_tasks[0].status is TaskStatus.DONE
