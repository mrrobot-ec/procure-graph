"""Credential entity: an issued scoped card, distinct from the scope it carries."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.errors import InvalidTransitionError
from procuregraph.domain.shared.ids import CredentialId, PaymentId


class CredentialState(StrEnum):
    ACTIVE = "active"
    LOCKED = "locked"
    USED = "used"
    RETIRED = "retired"
    EXPIRED = "expired"


CREDENTIAL_TRANSITIONS: Final = MappingProxyType(
    {
        CredentialState.ACTIVE: frozenset(
            {
                CredentialState.LOCKED,
                CredentialState.USED,
                CredentialState.RETIRED,
                CredentialState.EXPIRED,
            }
        ),
        CredentialState.LOCKED: frozenset(
            {CredentialState.ACTIVE, CredentialState.USED, CredentialState.RETIRED}
        ),
        CredentialState.USED: frozenset({CredentialState.RETIRED}),
        CredentialState.RETIRED: frozenset[CredentialState](),
        CredentialState.EXPIRED: frozenset[CredentialState](),
    }
)


@dataclass(eq=False)
class Credential:
    """One issued card for one proposal (replacement unsupported); compares by id.

    Invariant: state only moves along CREDENTIAL_TRANSITIONS — a retired or
    expired credential can never authorize again.
    """

    id: CredentialId
    proposal_id: PaymentId
    scope: CardScope
    state: CredentialState = field(default=CredentialState.ACTIVE)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Credential):
            return NotImplemented
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)

    def lock(self) -> None:
        self._move(CredentialState.LOCKED)

    def unlock(self) -> None:
        self._move(CredentialState.ACTIVE)

    def mark_used(self) -> None:
        self._move(CredentialState.USED)

    def retire(self) -> None:
        self._move(CredentialState.RETIRED)

    def expire(self) -> None:
        self._move(CredentialState.EXPIRED)

    def _move(self, target: CredentialState) -> None:
        if target not in CREDENTIAL_TRANSITIONS[self.state]:
            raise InvalidTransitionError("credential", self.state.value, target.value)
        self.state = target
