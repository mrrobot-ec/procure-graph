"""Grant reservations expose guarded intent transitions."""

from uuid import UUID

import pytest

from procuregraph.domain.agents.grant_reservation import (
    GrantReservation,
    InvalidReservationTransitionError,
    ReservationStatus,
)
from procuregraph.domain.shared.ids import GrantId, PaymentId
from procuregraph.domain.shared.money import USD, Money


def reservation() -> GrantReservation:
    return GrantReservation(
        id=UUID(int=1),
        grant_id=GrantId(UUID(int=2)),
        proposal_id=PaymentId(UUID(int=3)),
        amount=Money(100, USD),
    )


def test_commit_marks_reserved_money_committed() -> None:
    held = reservation()
    held.commit()
    assert held.status is ReservationStatus.COMMITTED


def test_release_marks_reserved_money_released() -> None:
    held = reservation()
    held.release()
    assert held.status is ReservationStatus.RELEASED


def test_a_terminal_reservation_cannot_transition_again() -> None:
    held = reservation()
    held.commit()
    with pytest.raises(InvalidReservationTransitionError, match="cannot transition"):
        held.release()
