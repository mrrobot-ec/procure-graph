"""MandateStatus vocabulary and its allowed-transitions table."""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Final

from procuregraph.domain.mandate.errors import InvalidMandateTransitionError


class MandateStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    COMPLETED = "completed"
    FROZEN = "frozen"
    FAILED = "failed"


MANDATE_TRANSITIONS: Final = MappingProxyType(
    {
        MandateStatus.DRAFT: frozenset({MandateStatus.ACTIVE, MandateStatus.FAILED}),
        MandateStatus.ACTIVE: frozenset(
            {MandateStatus.COMPLETED, MandateStatus.FROZEN, MandateStatus.FAILED}
        ),
        MandateStatus.FROZEN: frozenset({MandateStatus.ACTIVE, MandateStatus.FAILED}),
        MandateStatus.COMPLETED: frozenset[MandateStatus](),
        MandateStatus.FAILED: frozenset[MandateStatus](),
    }
)


def require_mandate_transition(current: MandateStatus, target: MandateStatus) -> MandateStatus:
    """Return the target status, raising when the move is not in the table."""
    if target not in MANDATE_TRANSITIONS[current]:
        raise InvalidMandateTransitionError(current.value, target.value)
    return target
