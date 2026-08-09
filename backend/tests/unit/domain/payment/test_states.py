"""ProposalState mirrors the DB CHECK exactly."""

from procuregraph.domain.payment.states import ProposalState


def test_states_are_the_canonical_lowercase_vocabulary() -> None:
    assert [s.value for s in ProposalState] == [
        "proposed",
        "policy_allowed",
        "policy_blocked",
        "policy_escalated",
        "reserved",
        "executing",
        "settled",
        "failed",
        "compensated",
    ]
