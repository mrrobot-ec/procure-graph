from procuregraph.infrastructure.db import proposal_converter
from tests.unit.infrastructure.db.conftest import proposal


def test_proposal_round_trip_with_optional_offer_and_task_links() -> None:
    source = proposal()
    assert proposal_converter.to_domain(proposal_converter.from_domain(source)) == source
    row = proposal_converter.from_domain(source)
    row["offer_id"] = None
    row["task_id"] = None
    converted = proposal_converter.to_domain(row)
    assert converted.offer_id is None
    assert converted.task_id is None
