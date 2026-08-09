"""Shared-kernel errors: the DomainError root and its machine-readable context."""

import pytest

from procuregraph.domain.shared.errors import (
    CurrencyMismatchError,
    DomainError,
    InvalidBasisPointsError,
    InvalidCurrencyError,
)


@pytest.mark.parametrize(
    "error",
    [
        CurrencyMismatchError("USD", "EUR"),
        InvalidCurrencyError("usd"),
        InvalidBasisPointsError(10001),
    ],
)
def test_every_shared_error_is_a_domain_error(error: DomainError) -> None:
    assert isinstance(error, DomainError)
    assert isinstance(error, Exception)


def test_errors_carry_machine_readable_context() -> None:
    mismatch = CurrencyMismatchError("USD", "EUR")
    assert (mismatch.left, mismatch.right) == ("USD", "EUR")
    assert InvalidCurrencyError("usd").currency == "usd"
    assert InvalidBasisPointsError(10001).value == 10001
