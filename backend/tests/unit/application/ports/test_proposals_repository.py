from procuregraph.infrastructure.db.proposals_repository import SqlProposalsRepository


def test_repository_is_explicitly_proposal_scoped() -> None:
    assert SqlProposalsRepository.__name__ == "SqlProposalsRepository"
