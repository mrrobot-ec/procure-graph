"""Root of the typed domain error hierarchy (never raise bare Exception)."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for every error raised by domain code."""


class CurrencyMismatchError(DomainError):
    """Raised when a money operation mixes two different currencies."""

    def __init__(self, left: str, right: str) -> None:
        super().__init__(f"cannot mix currencies {left!r} and {right!r}")
        self.left = left
        self.right = right


class InvalidCurrencyError(DomainError):
    """Raised when a currency code is not a three-letter uppercase ISO code."""

    def __init__(self, currency: str) -> None:
        super().__init__(f"invalid currency code {currency!r}")
        self.currency = currency


class InvalidBasisPointsError(DomainError):
    """Raised when a basis-points value falls outside 0..10000."""

    def __init__(self, value: int) -> None:
        super().__init__(f"basis points must be within 0..10000, got {value}")
        self.value = value
