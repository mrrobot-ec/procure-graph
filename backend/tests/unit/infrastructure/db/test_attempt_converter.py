from procuregraph.domain.payment.attempt import PaymentAttempt
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.infrastructure.db import attempt_converter
from tests.unit.infrastructure.db.conftest import proposal, uid


def test_attempt_round_trip_uses_durable_key_as_request_digest() -> None:
    proposal_value = proposal()
    source = PaymentAttempt(
        id=AttemptId(uid(40)),
        proposal_id=proposal_value.id,
        mission_id=proposal_value.mission_id,
        idempotency_key="attempt:test",
    )
    source.submit()
    row = attempt_converter.from_domain(source)
    assert row["request_digest"] == "attempt:test"
    assert attempt_converter.to_domain(row) == source
