from procuregraph.application.ports.records import GrantReservation, ReservationStatus
from procuregraph.domain.shared.ids import GrantId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db import grant_converter
from tests.unit.infrastructure.db.conftest import grant, proposal, uid


def test_grant_round_trip_with_optional_values() -> None:
    source = grant()
    assert grant_converter.to_domain(grant_converter.from_domain(source)) == source
    row = grant_converter.from_domain(source)
    row["mission_id"] = None
    row["max_total_minor"] = None
    restored = grant_converter.to_domain(row)
    assert restored.mission_id is None
    assert restored.max_total is None


def test_grant_reservation_round_trip() -> None:
    source = GrantReservation(
        id=uid(70),
        grant_id=GrantId(uid(32)),
        proposal_id=proposal().id,
        amount=Money(1_800, "USD"),
        status=ReservationStatus.COMMITTED,
    )
    assert (
        grant_converter.reservation_to_domain(grant_converter.reservation_from_domain(source))
        == source
    )
