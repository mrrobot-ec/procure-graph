"""PaymentProposal aggregate root: the only object that can request spending.

The model's text has no code path to money; a proposal moves through the
deterministic policy gate and the transitions table, nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from procuregraph.domain.payment.errors import InvalidProposalError
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.payment.states import ProposalState
from procuregraph.domain.payment.transitions import transition
from procuregraph.domain.shared.ids import (
    MissionId,
    OfferId,
    PaymentId,
    PoolId,
    ProviderId,
    TaskId,
)
from procuregraph.domain.shared.money import Money


@dataclass(eq=False)
class PaymentProposal:
    """Aggregate root for one proposed payment.

    Invariant: state only moves along PROPOSAL_TRANSITIONS (settled is terminal
    — new spend means a new proposal) and every move bumps the version.
    """

    id: PaymentId
    mission_id: MissionId
    pool_id: PoolId
    task_id: TaskId | None
    provider_id: ProviderId
    rail: Rail
    amount: Money
    offer_id: OfferId | None = None
    state: ProposalState = field(default=ProposalState.PROPOSED)
    version: int = field(default=1)

    def __post_init__(self) -> None:
        if not self.amount.is_positive:
            raise InvalidProposalError(
                f"proposal amounts must be positive, got {self.amount.amount_minor}"
            )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PaymentProposal):
            return NotImplemented
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)

    def allow(self) -> None:
        self._move(ProposalState.POLICY_ALLOWED)

    def block(self) -> None:
        self._move(ProposalState.POLICY_BLOCKED)

    def escalate(self) -> None:
        self._move(ProposalState.POLICY_ESCALATED)

    def reserve(self) -> None:
        self._move(ProposalState.RESERVED)

    def begin_execution(self) -> None:
        self._move(ProposalState.EXECUTING)

    def settle(self) -> None:
        self._move(ProposalState.SETTLED)

    def fail(self) -> None:
        self._move(ProposalState.FAILED)

    def compensate(self) -> None:
        self._move(ProposalState.COMPENSATED)

    def _move(self, target: ProposalState) -> None:
        self.state = transition(self.state, target)
        self.version += 1
