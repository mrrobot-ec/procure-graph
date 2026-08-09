"""BasisPoints bounds and ordering."""

import pytest

from procuregraph.domain.shared.errors import InvalidBasisPointsError
from procuregraph.domain.shared.quality import MAX_BASIS_POINTS, BasisPoints


@pytest.mark.parametrize("value", [0, 1, 9500, MAX_BASIS_POINTS])
def test_accepts_values_within_bounds(value: int) -> None:
    assert BasisPoints(value).value == value


@pytest.mark.parametrize("value", [-1, MAX_BASIS_POINTS + 1, 10**6])
def test_rejects_values_outside_bounds(value: int) -> None:
    with pytest.raises(InvalidBasisPointsError) as exc:
        BasisPoints(value)
    assert exc.value.value == value


def test_ordering_follows_the_integer_value() -> None:
    assert BasisPoints(8900) < BasisPoints(9500)
    assert BasisPoints(9600) >= BasisPoints(9500)
    assert BasisPoints(9500) == BasisPoints(9500)
