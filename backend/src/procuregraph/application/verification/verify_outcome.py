"""verify_outcome: run the held-out set against the delivered service and judge it.

Same rule as the audition: the buyer sends unlabeled holdout tickets, grades
the returned labels against its own key, and measures the latency itself. The
provider contributes labels and nothing else, so the 96.40% on the final screen
is a figure ProcureGraph computed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from procuregraph.application.ports.audition_runner import (
    AuditionRun,
    AuditionRunnerPort,
    InvocationFailure,
)
from procuregraph.application.ports.hidden_sets import HiddenSetPort
from procuregraph.application.ports.offers import ProviderOffer
from procuregraph.application.ports.outcome_verifications_repository import (
    OutcomeVerificationRecord,
)
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.application.ports.verification_explainer import (
    GradedVerificationFacts,
    VerificationExplainerPort,
    VerificationExplanation,
)
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.evidence.hashing import JsonValue
from procuregraph.domain.scoring.rubric import grade_labels
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import AttemptId, MissionId, TaskId
from procuregraph.domain.shared.quality import BasisPoints

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class VerifyOutcomeCommand:
    mission_id: MissionId
    task_id: TaskId
    attempt_id: AttemptId
    holdout_ref: str


@dataclass(frozen=True)
class VerificationOutcome:
    passed: bool
    quality: BasisPoints | None
    elapsed_ms: int | None
    reason: str
    llm_explanation: VerificationExplanation | None = None
    verification_id: UUID | None = None


def processing_endpoint(offer: ProviderOffer | None) -> str:
    """Where the delivered service actually processes tickets.

    For an x402 provider that is the paid production endpoint. For the card
    rail the purchase endpoint is a *checkout* — it takes a card id, not a
    batch — so the holdout runs on the provider's ticket-processing endpoint
    instead. Sending a holdout to a checkout URL would fail verification for a
    reason that has nothing to do with delivered quality.
    """
    if offer is None:
        raise RuntimeError("outcome verification requires a persisted selected offer")
    return offer.trial_endpoint_url or offer.endpoint_url


@dataclass(frozen=True)
class VerifyOutcome:
    """The holdout is disjoint from the audition set; the mandate floor decides."""

    uow: UnitOfWorkFactory
    runner: AuditionRunnerPort
    hidden_sets: HiddenSetPort
    clock: Clock
    explainer: VerificationExplainerPort | None = None

    async def execute(self, command: VerifyOutcomeCommand) -> VerificationOutcome:
        async with self.uow() as uow:
            existing = await uow.outcome_verifications.for_attempt(command.attempt_id)
        if existing is not None:
            if existing.mission_id != command.mission_id or existing.task_id != command.task_id:
                raise RuntimeError("verification artifact belongs to another mission or task")
            return VerificationOutcome(
                passed=existing.verdict == "pass",
                quality=BasisPoints(existing.quality_bp),
                elapsed_ms=existing.elapsed_ms,
                reason="replayed",
                verification_id=existing.id,
            )
        tickets = self.hidden_sets.tickets(command.holdout_ref)
        answer_key = self.hidden_sets.answer_key(command.holdout_ref)
        async with self.uow() as uow:
            selected = await uow.offers.selected_for_mission(command.mission_id)
        run = await self.runner.run(
            AuditionRun(
                endpoint_url=processing_endpoint(selected),
                dataset_ref=command.holdout_ref,
                idempotency_key=f"verify:{command.attempt_id}",
                tickets=tickets,
            )
        )
        async with self.uow() as uow:
            mandate = await uow.mandates.get_for_update(command.mission_id)
            minimum_quality = mandate.minimum_quality
            deadline_seconds = mandate.deadline_seconds
            tickets_processed = mandate.quantity
        explanation: VerificationExplanation | None = None
        if isinstance(run, InvocationFailure):
            outcome = VerificationOutcome(
                passed=False, quality=None, elapsed_ms=None, reason=run.reason
            )
        else:
            graded = grade_labels(answer_key, run.labels)
            within_quality = graded.quality >= minimum_quality
            within_deadline = run.latency_ms <= deadline_seconds * 1000
            passed = within_quality and within_deadline
            facts = GradedVerificationFacts(
                verdict="pass" if passed else "fail",
                computed_quality_bp=graded.quality.value,
                target_quality_bp=minimum_quality.value,
                elapsed_ms=run.latency_ms,
            )
            explanation = await self._explain(facts, run.raw_samples)
            outcome = VerificationOutcome(
                passed=passed,
                quality=graded.quality,
                elapsed_ms=run.latency_ms,
                reason="verified" if passed else "below_target",
                llm_explanation=explanation,
            )
        payload: dict[str, JsonValue] = {
            "attempt_id": str(command.attempt_id),
            "quality_bp": outcome.quality.value if outcome.quality else None,
            "elapsed_ms": outcome.elapsed_ms,
            "reason": outcome.reason,
            "state": "verified" if outcome.passed else "failed",
            # The final screen quotes a duration and a ticket count;
            # both are re-derived here from measured facts, never typed in.
            "duration_seconds": (
                outcome.elapsed_ms // 1000 if outcome.elapsed_ms is not None else None
            ),
            "tickets_processed": tickets_processed,
        }
        if explanation is not None:
            payload["llm_explanation"] = _explanation_payload(explanation)
        async with self.uow() as uow:
            verification = OutcomeVerificationRecord(
                id=_verification_id(command.attempt_id),
                mission_id=command.mission_id,
                task_id=command.task_id,
                attempt_id=command.attempt_id,
                quality_bp=outcome.quality.value if outcome.quality is not None else 0,
                elapsed_ms=outcome.elapsed_ms if outcome.elapsed_ms is not None else 0,
                verdict="pass" if outcome.passed else "fail",
            )
            await uow.outcome_verifications.add(verification)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="verification.completed"
                    if outcome.passed
                    else "verification.failed",
                    occurred_at=self.clock.now(),
                    task_id=command.task_id,
                    payload=payload,
                ),
            )
            await uow.commit()
        return VerificationOutcome(
            passed=outcome.passed,
            quality=outcome.quality,
            elapsed_ms=outcome.elapsed_ms,
            reason=outcome.reason,
            llm_explanation=outcome.llm_explanation,
            verification_id=verification.id,
        )

    async def _explain(
        self,
        facts: GradedVerificationFacts,
        sample_outputs: tuple[str, ...],
    ) -> VerificationExplanation | None:
        if self.explainer is None:
            return None
        try:
            return await self.explainer.explain(facts, sample_outputs)
        except Exception as error:
            # Interpretation is deliberately non-authoritative: transport,
            # refusal, or validation failure cannot change or suppress facts.
            _LOGGER.warning("outcome_verifier explanation unavailable: %s", type(error).__name__)
            return None


def _explanation_payload(explanation: VerificationExplanation) -> dict[str, JsonValue]:
    facts = explanation.facts
    return {
        "source": "llm_explanation",
        "role": "outcome_verifier",
        "prompt_version": explanation.prompt_version,
        "system_fingerprint": explanation.system_fingerprint,
        "verification": {
            "verdict": facts.verdict,
            "computed_quality_bp": facts.computed_quality_bp,
            "target_quality_bp": facts.target_quality_bp,
            "elapsed_ms": facts.elapsed_ms,
        },
        "failure_categories": list(explanation.failure_categories),
        "anomalies": list(explanation.anomalies),
        "flags": list(explanation.flags),
    }


def _verification_id(attempt_id: AttemptId) -> UUID:
    return uuid5(NAMESPACE_URL, f"procuregraph-outcome-verification:{attempt_id}")
