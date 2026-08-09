"""verify_outcome: the holdout run against the mandate's floor and deadline."""

import dataclasses
from dataclasses import dataclass, field
from uuid import UUID

import pytest

from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    InvocationFailure,
)
from procuregraph.application.ports.verification_explainer import (
    GradedVerificationFacts,
    VerificationExplanation,
)
from procuregraph.application.verification.verify_outcome import (
    VerifyOutcome,
    VerifyOutcomeCommand,
    processing_endpoint,
)
from procuregraph.domain.shared.ids import AttemptId, MissionId, TaskId
from tests.unit.application.conftest import MISSION, PURCHASE_TASK
from tests.unit.application.fakes import (
    FakeAuditionRunner,
    FakeHiddenSets,
    FixedClock,
    Stores,
    uow_factory,
)

ATTEMPT = AttemptId(UUID(int=0x600))
ANSWER_KEY = {f"holdout-{index:03}": "billing" for index in range(250)}


@dataclass
class RecordingExplainer:
    result: VerificationExplanation | Exception
    calls: list[tuple[GradedVerificationFacts, tuple[str, ...]]] = field(default_factory=list)

    async def explain(
        self, facts: GradedVerificationFacts, samples: tuple[str, ...]
    ) -> VerificationExplanation:
        self.calls.append((facts, samples))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_processing_endpoint_requires_a_persisted_selected_offer() -> None:
    with pytest.raises(RuntimeError, match="persisted selected offer"):
        processing_endpoint(None)


def predicted_labels(correct: int) -> dict[str, str]:
    return {
        ticket_id: "billing" if index < correct else "bug"
        for index, ticket_id in enumerate(ANSWER_KEY)
    }


def make_handler(stores: Stores) -> tuple[VerifyOutcome, FakeAuditionRunner]:
    runner = FakeAuditionRunner(stores)
    handler = VerifyOutcome(
        uow=uow_factory(stores),
        runner=runner,
        hidden_sets=FakeHiddenSets({"holdout-v1": ANSWER_KEY}),
        clock=FixedClock(),
    )
    return handler, runner


def command() -> VerifyOutcomeCommand:
    return VerifyOutcomeCommand(
        mission_id=MISSION,
        task_id=TaskId(PURCHASE_TASK),
        attempt_id=ATTEMPT,
        holdout_ref="holdout-v1",
    )


@pytest.mark.usefixtures("mission")
async def test_the_demo_outcome_verifies_at_9640_bp(stores: Stores) -> None:
    handler, runner = make_handler(stores)
    runner.outcome = AuditionLabels(labels=predicted_labels(241), latency_ms=161_000)
    outcome = await handler.execute(command())
    assert outcome.passed
    assert outcome.quality is not None
    assert outcome.quality.value == 9640
    assert outcome.reason == "verified"
    assert stores.ledger_types(MISSION) == ["verification.completed"]
    assert runner.runs[0].idempotency_key == f"verify:{ATTEMPT}"
    assert runner.runs[0].dataset_ref == "holdout-v1"
    assert len(runner.runs[0].tickets) == 250
    assert outcome.verification_id in stores.outcome_verifications


@pytest.mark.usefixtures("mission")
async def test_a_persisted_verification_replays_without_invoking_the_provider(
    stores: Stores,
) -> None:
    handler, runner = make_handler(stores)
    runner.outcome = AuditionLabels(labels=predicted_labels(241), latency_ms=161_000)
    first = await handler.execute(command())
    runner.runs.clear()

    replay = await handler.execute(command())

    assert replay.verification_id == first.verification_id
    assert replay.passed
    assert replay.reason == "replayed"
    assert runner.runs == []


@pytest.mark.usefixtures("mission")
async def test_cross_mission_verification_replay_is_rejected(stores: Stores) -> None:
    handler, runner = make_handler(stores)
    runner.outcome = AuditionLabels(labels=predicted_labels(241), latency_ms=161_000)
    await handler.execute(command())
    stored = next(iter(stores.outcome_verifications.values()))
    stores.outcome_verifications[stored.id] = dataclasses.replace(
        stored, mission_id=MissionId(UUID(int=0xBAD))
    )
    with pytest.raises(RuntimeError, match="another mission"):
        await handler.execute(command())


@pytest.mark.usefixtures("mission")
async def test_quality_below_the_floor_fails(stores: Stores) -> None:
    handler, runner = make_handler(stores)
    runner.outcome = AuditionLabels(labels=predicted_labels(235), latency_ms=1000)
    outcome = await handler.execute(command())
    assert not outcome.passed
    assert outcome.reason == "below_target"
    assert stores.ledger_types(MISSION) == ["verification.failed"]


@pytest.mark.usefixtures("mission")
async def test_blowing_the_deadline_fails_even_at_high_quality(stores: Stores) -> None:
    handler, runner = make_handler(stores)
    runner.outcome = AuditionLabels(labels=predicted_labels(248), latency_ms=301_000)
    outcome = await handler.execute(command())
    assert not outcome.passed


@pytest.mark.usefixtures("mission")
async def test_an_invocation_failure_is_a_failed_verification_with_the_reason(
    stores: Stores,
) -> None:
    handler, runner = make_handler(stores)
    runner.outcome = InvocationFailure(stage="invoke", reason="timeout", retryable=True)
    outcome = await handler.execute(command())
    assert not outcome.passed
    assert outcome.quality is None
    assert outcome.reason == "timeout"


@pytest.mark.usefixtures("mission")
async def test_live_explanation_is_ledgered_beside_unchanged_deterministic_facts(
    stores: Stores,
) -> None:
    facts = GradedVerificationFacts("pass", 9_640, 9_500, 161_000)
    explanation = VerificationExplanation(
        facts=facts,
        failure_categories=(),
        anomalies=("explanation only",),
        flags=(),
        prompt_version="live-eval-outcome-verifier-v2",
        system_fingerprint="fp-live",
    )
    explainer = RecordingExplainer(explanation)
    handler, runner = make_handler(stores)
    handler = VerifyOutcome(
        uow=handler.uow,
        runner=runner,
        hidden_sets=handler.hidden_sets,
        clock=handler.clock,
        explainer=explainer,
    )
    runner.outcome = AuditionLabels(
        labels=predicted_labels(241),
        latency_ms=161_000,
        raw_samples=("holdout-249 -> billing",),
    )

    outcome = await handler.execute(command())

    assert outcome.passed
    assert outcome.llm_explanation == explanation
    assert explainer.calls == [(facts, ("holdout-249 -> billing",))]
    payload = stores.chained_events[MISSION][-1].envelope.payload
    assert payload["quality_bp"] == 9_640
    assert payload["state"] == "verified"
    assert payload["llm_explanation"] == {
        "source": "llm_explanation",
        "role": "outcome_verifier",
        "prompt_version": "live-eval-outcome-verifier-v2",
        "system_fingerprint": "fp-live",
        "verification": {
            "verdict": "pass",
            "computed_quality_bp": 9_640,
            "target_quality_bp": 9_500,
            "elapsed_ms": 161_000,
        },
        "failure_categories": [],
        "anomalies": ["explanation only"],
        "flags": [],
    }


@pytest.mark.usefixtures("mission")
async def test_explanation_failure_cannot_change_routing_or_fact_persistence(
    stores: Stores,
) -> None:
    handler, runner = make_handler(stores)
    handler = VerifyOutcome(
        uow=handler.uow,
        runner=runner,
        hidden_sets=handler.hidden_sets,
        clock=handler.clock,
        explainer=RecordingExplainer(ConnectionError("offline")),
    )
    runner.outcome = AuditionLabels(labels=predicted_labels(241), latency_ms=161_000)

    outcome = await handler.execute(command())

    assert outcome.passed
    assert outcome.llm_explanation is None
    payload = stores.chained_events[MISSION][-1].envelope.payload
    assert payload["quality_bp"] == 9_640
    assert "llm_explanation" not in payload
