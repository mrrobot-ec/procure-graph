from typing import Protocol

from procuregraph.application.ports.policy_evaluations import PolicyEvaluation
from procuregraph.domain.payment.proposal import PaymentProposal
from procuregraph.domain.shared.ids import PaymentId


class ProposalsRepository(Protocol):
    async def add(self, proposal: PaymentProposal) -> None: ...

    async def get(self, proposal_id: PaymentId) -> PaymentProposal | None: ...

    async def get_for_update(self, proposal_id: PaymentId) -> PaymentProposal: ...

    async def append_policy_evaluation(self, evaluation: PolicyEvaluation) -> None: ...

    async def evaluations_for(self, proposal_id: PaymentId) -> tuple[PolicyEvaluation, ...]: ...
