from procuregraph.application.ports.records import (
    RailOperation,
    RailOperationType,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import AttemptId, CredentialId
from procuregraph.infrastructure.db import rail_operation_converter
from tests.unit.infrastructure.db.conftest import proposal, uid


def test_rail_operations_round_trip_both_rail_spellings_and_optionals() -> None:
    source = RailOperation(
        id=uid(90),
        rail=Rail.RAIN_CARD,
        operation_type=RailOperationType.ISSUE_CARD,
        proposal_id=proposal().id,
        idempotency_key="op:test",
        request_digest="digest",
        attempt_id=AttemptId(uid(91)),
        credential_id=CredentialId(uid(92)),
        external_ref="card",
        failure_class="none",
    )
    assert (
        rail_operation_converter.to_domain(rail_operation_converter.from_domain(source)) == source
    )
    source.rail = Rail.X402
    source.attempt_id = None
    source.credential_id = None
    assert (
        rail_operation_converter.to_domain(rail_operation_converter.from_domain(source)) == source
    )
