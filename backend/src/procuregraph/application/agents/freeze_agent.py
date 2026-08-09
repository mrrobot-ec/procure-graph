"""freeze_agent: freeze the agent and revoke its MISSION-SCOPED grant only.

The org-level grant is untouched (design/02 §3): a security block quarantines
one mission's authority, not the agent's whole future.
"""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.agents.events import AgentFrozen, SpendGrantRevoked
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.events import DomainEvent
from procuregraph.domain.shared.ids import AgentId, MissionId


@dataclass(frozen=True)
class FreezeAgentCommand:
    agent_id: AgentId
    mission_id: MissionId
    reason: str


@dataclass(frozen=True)
class FreezeAgentResult:
    frozen: bool
    grant_revoked: bool
    replayed: bool = False


@dataclass(frozen=True)
class FreezeAgent:
    """Mission-scoped quarantine; resumption goes through human escalation."""

    uow: UnitOfWorkFactory
    clock: Clock
    publisher: EventPublisher

    async def execute(self, command: FreezeAgentCommand) -> FreezeAgentResult:
        async with self.uow() as uow:
            agent = await uow.agents.get_for_update(command.agent_id)
            if agent.status is AgentStatus.FROZEN:
                return FreezeAgentResult(frozen=True, grant_revoked=False, replayed=True)
            agent.freeze()
            grant = await uow.grants.mission_grant_for_update(command.agent_id, command.mission_id)
            revoked = False
            if grant is not None and grant.is_active:
                grant.revoke(self.clock.now())
                revoked = True
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="agent.frozen",
                    occurred_at=self.clock.now(),
                    payload={
                        "agent_id": str(command.agent_id),
                        "reason": command.reason,
                        "grant_revoked": revoked,
                        "state": "frozen",
                    },
                ),
            )
            await uow.commit()
        events: tuple[DomainEvent, ...] = (AgentFrozen(command.agent_id),)
        if revoked and grant is not None:
            events = (*events, SpendGrantRevoked(command.agent_id, grant.id))
        await self.publisher.publish(events)
        return FreezeAgentResult(frozen=True, grant_revoked=revoked)
