"""Money value object: integer minor units, refuses cross-currency arithmetic."""

from __future__ import annotations

import string
from dataclasses import dataclass
from typing import Final

from procuregraph.domain.shared.errors import CurrencyMismatchError, InvalidCurrencyError

USD: Final = "USD"

_CURRENCY_CODE_LENGTH: Final = 3
_UPPERCASE: Final = frozenset(string.ascii_uppercase)


@dataclass(frozen=True)
class Money:
    """An exact amount in integer minor units of a single currency.

    Invariant: every arithmetic operation and ordering comparison refuses to
    mix currencies by raising CurrencyMismatchError.
    """

    amount_minor: int
    currency: str

    def __post_init__(self) -> None:
        if len(self.currency) != _CURRENCY_CODE_LENGTH or not set(self.currency) <= _UPPERCASE:
            raise InvalidCurrencyError(self.currency)

    @classmethod
    def zero(cls, currency: str) -> Money:
        return cls(0, currency)

    def _require_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise CurrencyMismatchError(self.currency, other.currency)

    def __add__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount_minor + other.amount_minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._require_same_currency(other)
        return Money(self.amount_minor - other.amount_minor, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount_minor < other.amount_minor

    def __le__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount_minor <= other.amount_minor

    def __gt__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount_minor > other.amount_minor

    def __ge__(self, other: Money) -> bool:
        self._require_same_currency(other)
        return self.amount_minor >= other.amount_minor

    @property
    def is_positive(self) -> bool:
        return self.amount_minor > 0

    @property
    def is_negative(self) -> bool:
        return self.amount_minor < 0
