"""BasisPoints value object: integer quality/rate measure bounded to 0..10000."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from procuregraph.domain.shared.errors import InvalidBasisPointsError

MAX_BASIS_POINTS: Final = 10_000


@dataclass(frozen=True, order=True)
class BasisPoints:
    """A quality score or rate expressed in integer basis points (0..10000)."""

    value: int

    def __post_init__(self) -> None:
        if not 0 <= self.value <= MAX_BASIS_POINTS:
            raise InvalidBasisPointsError(self.value)
