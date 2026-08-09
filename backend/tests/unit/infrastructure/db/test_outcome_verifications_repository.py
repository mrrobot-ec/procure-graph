from procuregraph.infrastructure.db.outcome_verifications_repository import (
    SqlOutcomeVerificationsRepository,
)


def test_repository_is_explicitly_outcome_verification_scoped() -> None:
    assert SqlOutcomeVerificationsRepository.__name__ == "SqlOutcomeVerificationsRepository"
