"""The PaymentProposal allowed-transitions table (design/01 §5) and its guard.

Settled proposals are immutable: `settled` has no outgoing edges, so any
post-settlement spend request must become a NEW proposal through the same gate.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

from procuregraph.domain.payment.errors import InvalidTransitionError
from procuregraph.domain.payment.states import ProposalState

PROPOSAL_TRANSITIONS: Final = MappingProxyType(
    {
        ProposalState.PROPOSED: frozenset(
            {
                ProposalState.POLICY_ALLOWED,
                ProposalState.POLICY_BLOCKED,
                ProposalState.POLICY_ESCALATED,
            }
        ),
        ProposalState.POLICY_ALLOWED: frozenset({ProposalState.RESERVED}),
        ProposalState.POLICY_ESCALATED: frozenset(
            {ProposalState.POLICY_ALLOWED, ProposalState.POLICY_BLOCKED}
        ),
        ProposalState.RESERVED: frozenset({ProposalState.EXECUTING}),
        ProposalState.EXECUTING: frozenset({ProposalState.SETTLED, ProposalState.FAILED}),
        ProposalState.FAILED: frozenset({ProposalState.COMPENSATED}),
        ProposalState.POLICY_BLOCKED: frozenset[ProposalState](),
        ProposalState.SETTLED: frozenset[ProposalState](),
        ProposalState.COMPENSATED: frozenset[ProposalState](),
    }
)


def transition(current: ProposalState, target: ProposalState) -> ProposalState:
    """Return the target state, raising InvalidTransitionError when not in the table."""
    if target not in PROPOSAL_TRANSITIONS[current]:
        raise InvalidTransitionError("payment_proposal", current.value, target.value)
    return target
