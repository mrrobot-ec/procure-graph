"""Mission idempotency claim vocabulary."""

from procuregraph.application.ports.mission_idempotency import (
    MissionClaimDisposition,
    MissionCreationClaim,
)


def test_failed_rows_are_represented_as_retry_claims() -> None:
    claim = MissionCreationClaim(MissionClaimDisposition.RETRY)
    assert claim.response is None
