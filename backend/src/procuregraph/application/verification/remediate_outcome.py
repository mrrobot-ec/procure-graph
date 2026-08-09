"""remediate_outcome: after a failed verification — degrade or fail, NEVER re-buy.

This handler deliberately has no rail, card, or payment ports: a post-purchase
failure can never re-enter the purchase saga (design/01 §6).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from procuregraph.application.ports.tasks import TaskStatus
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import MissionId, TaskId


class RemediationDecision(StrEnum):
    ACCEPT_DEGRADED = "accept_degraded"
    RECONCILE_FAILED = "reconcile_failed"


@dataclass(frozen=True)
class RemediateOutcomeCommand:
    mission_id: MissionId
    task_id: TaskId
    verification_id: UUID


@dataclass(frozen=True)
class RemediateOutcomeResult:
    decision: RemediationDecision


@dataclass(frozen=True)
class RemediateOutcome:
    """Accept a near-miss within tolerance; otherwise the mission fails cleanly."""

    uow: UnitOfWorkFactory
    clock: Clock
    tolerance_bp: int = 100

    async def execute(self, command: RemediateOutcomeCommand) -> RemediateOutcomeResult:
        async with self.uow() as uow:
            mandate = await uow.mandates.get_for_update(command.mission_id)
            verification = await uow.outcome_verifications.get(command.verification_id)
            if (
                verification is None
                or verification.mission_id != command.mission_id
                or verification.task_id != command.task_id
            ):
                raise RuntimeError("remediation requires matching persisted verification evidence")
            floor = mandate.minimum_quality.value
            measured = verification.quality_bp
            if measured >= floor - self.tolerance_bp:
                decision = RemediationDecision.ACCEPT_DEGRADED
            else:
                decision = RemediationDecision.RECONCILE_FAILED
                await uow.tasks.update_status(command.task_id, TaskStatus.FAILED)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="outcome.remediated",
                    occurred_at=self.clock.now(),
                    task_id=command.task_id,
                    payload={
                        "decision": decision.value,
                        "measured_quality_bp": measured,
                        "floor_bp": floor,
                        "tolerance_bp": self.tolerance_bp,
                    },
                ),
            )
            await uow.commit()
        return RemediateOutcomeResult(decision=decision)
