"""assess_quorum: is the surviving evidence enough to select on?"""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import MissionId


@dataclass(frozen=True)
class AssessQuorumCommand:
    mission_id: MissionId
    minimum_evidence: int = 2


@dataclass(frozen=True)
class QuorumAssessment:
    proceed: bool
    evidence_count: int
    minimum_evidence: int


@dataclass(frozen=True)
class AssessQuorum:
    """Expected audition failures reduce evidence; selection needs a quorum of it."""

    uow: UnitOfWorkFactory
    clock: Clock

    async def execute(self, command: AssessQuorumCommand) -> QuorumAssessment:
        async with self.uow() as uow:
            evidence = await uow.auditions.for_mission(command.mission_id)
            assessment = QuorumAssessment(
                proceed=len(evidence) >= command.minimum_evidence,
                evidence_count=len(evidence),
                minimum_evidence=command.minimum_evidence,
            )
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="quorum.assessed",
                    occurred_at=self.clock.now(),
                    payload={
                        "proceed": assessment.proceed,
                        "evidence_count": assessment.evidence_count,
                        "minimum_evidence": assessment.minimum_evidence,
                    },
                ),
            )
            await uow.commit()
        return assessment
