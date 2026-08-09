"""PaymentAttempt entity and AttemptStatus, including the settlement_unknown hold.

`settlement_unknown` never auto-compensates: it holds the reservation until
reconciliation proves settled or failed (design/01 correction 8).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from procuregraph.domain.payment.errors import InvalidTransitionError
from procuregraph.domain.shared.ids import AttemptId, MissionId, PaymentId


class AttemptStatus(StrEnum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    RECONCILING = "reconciling"
    SETTLEMENT_UNKNOWN = "settlement_unknown"
    CONFIRMED = "confirmed"
    FAILED = "failed"


ATTEMPT_TRANSITIONS: Final = MappingProxyType(
    {
        AttemptStatus.PENDING: frozenset({AttemptStatus.SUBMITTED}),
        AttemptStatus.SUBMITTED: frozenset(
            {AttemptStatus.RECONCILING, AttemptStatus.CONFIRMED, AttemptStatus.FAILED}
        ),
        AttemptStatus.RECONCILING: frozenset(
            {AttemptStatus.SETTLEMENT_UNKNOWN, AttemptStatus.CONFIRMED, AttemptStatus.FAILED}
        ),
        AttemptStatus.SETTLEMENT_UNKNOWN: frozenset(
            {AttemptStatus.CONFIRMED, AttemptStatus.FAILED}
        ),
        AttemptStatus.CONFIRMED: frozenset[AttemptStatus](),
        AttemptStatus.FAILED: frozenset[AttemptStatus](),
    }
)


@dataclass(eq=False)
class PaymentAttempt:
    """One rail-level execution of a proposal; compares by id.

    Invariant: status only moves along ATTEMPT_TRANSITIONS — `confirmed`
    never regresses, and unknown settlements resolve exactly once.
    """

    id: AttemptId
    proposal_id: PaymentId
    mission_id: MissionId
    idempotency_key: str
    status: AttemptStatus = field(default=AttemptStatus.PENDING)
    rail_ref: str | None = None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PaymentAttempt):
            return NotImplemented
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)

    def submit(self) -> None:
        self._move(AttemptStatus.SUBMITTED)

    def begin_reconciliation(self) -> None:
        self._move(AttemptStatus.RECONCILING)

    def hold_as_settlement_unknown(self) -> None:
        self._move(AttemptStatus.SETTLEMENT_UNKNOWN)

    def confirm(self, rail_ref: str) -> None:
        self._move(AttemptStatus.CONFIRMED)
        self.rail_ref = rail_ref

    def fail(self) -> None:
        self._move(AttemptStatus.FAILED)

    @property
    def is_live(self) -> bool:
        """Mirrors the DB partial-unique guard: every non-failed attempt is live."""
        return self.status is not AttemptStatus.FAILED

    def _move(self, target: AttemptStatus) -> None:
        if target not in ATTEMPT_TRANSITIONS[self.status]:
            raise InvalidTransitionError("payment_attempt", self.status.value, target.value)
        self.status = target
