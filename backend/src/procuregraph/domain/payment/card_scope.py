"""CardScope VO: the credential-minimization envelope a card is issued under.

Policy defaults (design/04 Layer 2): merchant lock, limit = exact amount,
short expiry window, single use, no recurring.
"""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.domain.payment.errors import InvalidCardScopeError
from procuregraph.domain.shared.money import Money


@dataclass(frozen=True)
class CardScope:
    """The scope a scoped card is locked to at issuance."""

    merchant_lock: str
    limit: Money
    expires_after_minutes: int
    single_use: bool = True
    recurring_allowed: bool = False

    def __post_init__(self) -> None:
        if not self.merchant_lock:
            raise InvalidCardScopeError("card scope requires a merchant lock")
        if not self.limit.is_positive:
            raise InvalidCardScopeError(
                f"card scope limit must be positive, got {self.limit.amount_minor}"
            )
        if self.expires_after_minutes <= 0:
            raise InvalidCardScopeError(
                f"card scope expiry must be positive, got {self.expires_after_minutes}"
            )
