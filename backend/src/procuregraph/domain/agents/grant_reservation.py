"""Grant reservation entity with guarded financial transitions."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from procuregraph.domain.shared.errors import DomainError
from procuregraph.domain.shared.ids import GrantId, PaymentId
from procuregraph.domain.shared.money import Money


class ReservationStatus(StrEnum):
    RESERVED = "reserved"
    COMMITTED = "committed"
    RELEASED = "released"


class InvalidReservationTransitionError(DomainError):
    """Raised when committed/released financial intent is changed."""


@dataclass
class GrantReservation:
    id: UUID
    grant_id: GrantId
    proposal_id: PaymentId
    amount: Money
    status: ReservationStatus = ReservationStatus.RESERVED

    def commit(self) -> None:
        self._transition(ReservationStatus.COMMITTED)

    def release(self) -> None:
        self._transition(ReservationStatus.RELEASED)

    def _transition(self, target: ReservationStatus) -> None:
        if self.status is not ReservationStatus.RESERVED:
            raise InvalidReservationTransitionError(
                f"reservation cannot transition from {self.status} to {target}"
            )
        self.status = target
