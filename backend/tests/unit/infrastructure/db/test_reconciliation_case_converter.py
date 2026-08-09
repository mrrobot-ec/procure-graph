from procuregraph.application.ports.records import ReconciliationCase
from procuregraph.domain.shared.ids import AttemptId
from procuregraph.infrastructure.db import reconciliation_case_converter
from tests.unit.infrastructure.db.conftest import uid


def test_reconciliation_case_round_trip() -> None:
    source = ReconciliationCase(uid(100), AttemptId(uid(101)), "unknown")
    assert (
        reconciliation_case_converter.to_domain(reconciliation_case_converter.from_domain(source))
        == source
    )
