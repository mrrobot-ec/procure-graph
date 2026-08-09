"""PaymentProposal aggregate: intent methods, versioning, settled immutability."""

import pytest

from procuregraph.domain.payment.errors import InvalidProposalError, InvalidTransitionError
from procuregraph.domain.payment.states import ProposalState
from tests.unit.domain.payment.conftest import make_proposal


class TestConstruction:
    def test_a_new_proposal_starts_proposed_at_version_one(self) -> None:
        proposal = make_proposal()
        assert proposal.state is ProposalState.PROPOSED
        assert proposal.version == 1

    @pytest.mark.parametrize("amount", [0, -5])
    def test_non_positive_amounts_are_rejected(self, amount: int) -> None:
        with pytest.raises(InvalidProposalError):
            make_proposal(amount_minor=amount)


class TestIdentity:
    def test_proposals_compare_by_id(self) -> None:
        assert make_proposal(uid=1) == make_proposal(uid=1)
        assert make_proposal(uid=1) != make_proposal(uid=2)
        assert hash(make_proposal(uid=1)) == hash(make_proposal(uid=1))

    def test_comparison_with_a_non_proposal_is_not_equality(self) -> None:
        assert make_proposal() != "not-a-proposal"


class TestLifecycle:
    def test_the_happy_path_bumps_the_version_at_every_step(self) -> None:
        proposal = make_proposal()
        proposal.allow()
        proposal.reserve()
        proposal.begin_execution()
        proposal.settle()
        assert proposal.state is ProposalState.SETTLED
        assert proposal.version == 5

    def test_the_block_path(self) -> None:
        proposal = make_proposal()
        proposal.block()
        assert proposal.state is ProposalState.POLICY_BLOCKED

    def test_the_escalate_approve_path_re_enters_allow(self) -> None:
        proposal = make_proposal()
        proposal.escalate()
        proposal.allow()
        assert proposal.state is ProposalState.POLICY_ALLOWED

    def test_the_escalate_reject_path_blocks(self) -> None:
        proposal = make_proposal()
        proposal.escalate()
        proposal.block()
        assert proposal.state is ProposalState.POLICY_BLOCKED

    def test_the_failure_path_compensates(self) -> None:
        proposal = make_proposal()
        proposal.allow()
        proposal.reserve()
        proposal.begin_execution()
        proposal.fail()
        proposal.compensate()
        assert proposal.state is ProposalState.COMPENSATED


class TestSettledImmutability:
    def test_a_settled_proposal_refuses_every_further_move(self) -> None:
        proposal = make_proposal()
        proposal.allow()
        proposal.reserve()
        proposal.begin_execution()
        proposal.settle()
        version_at_settlement = proposal.version
        for intent in (
            proposal.allow,
            proposal.block,
            proposal.escalate,
            proposal.reserve,
            proposal.begin_execution,
            proposal.settle,
            proposal.fail,
            proposal.compensate,
        ):
            with pytest.raises(InvalidTransitionError):
                intent()
        assert proposal.state is ProposalState.SETTLED
        assert proposal.version == version_at_settlement
