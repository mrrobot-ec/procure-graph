"""reconcile: the mission's closing invariant check and terminal status."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.mandate.events import MandateCompleted, MandateFailed
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.events import DomainEvent
from procuregraph.domain.shared.ids import MissionId


@dataclass(frozen=True)
class ReconcileCommand:
    mission_id: MissionId


@dataclass(frozen=True)
class ReconcileResult:
    completed: bool
    discrepancies: tuple[str, ...]
    total_spent_minor: int
    total_remaining_minor: int


@dataclass(frozen=True)
class Reconcile:
    """Every pool identity must hold and no reservation may remain outstanding."""

    uow: UnitOfWorkFactory
    clock: Clock
    publisher: EventPublisher

    async def execute(self, command: ReconcileCommand) -> ReconcileResult:
        async with self.uow() as uow:
            mandate = await uow.mandates.get_for_update(command.mission_id)
            pools = await uow.pools.with_accounts_locked(command.mission_id)
            discrepancies: list[str] = []
            spent = 0
            remaining = 0
            for pool in pools:
                balances = (
                    pool.available_balance.amount_minor
                    + pool.reserved_balance.amount_minor
                    + pool.spent_balance.amount_minor
                )
                if balances != pool.allocated.amount_minor:
                    discrepancies.append(f"pool {pool.key}: balances diverge from allocation")
                if pool.reserved_balance.is_positive:
                    discrepancies.append(f"pool {pool.key}: reservation still outstanding")
                spent += pool.spent_balance.amount_minor
                remaining += pool.available_balance.amount_minor
            completed = not discrepancies
            event: DomainEvent
            if completed:
                mandate.complete()
                event = MandateCompleted(command.mission_id)
            else:
                mandate.fail()
                event = MandateFailed(command.mission_id)
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="mission.completed" if completed else "mission.failed",
                    occurred_at=self.clock.now(),
                    payload={
                        "completed": completed,
                        "status": "completed" if completed else "failed",
                        "reason": "" if completed else "; ".join(discrepancies),
                        "discrepancies": list(discrepancies),
                        "total_spent_minor": spent,
                        "total_remaining_minor": remaining,
                    },
                ),
            )
            await uow.commit()
        await self.publisher.publish((event,))
        return ReconcileResult(
            completed=completed,
            discrepancies=tuple(discrepancies),
            total_spent_minor=spent,
            total_remaining_minor=remaining,
        )
