"""CardIssuancePort: the purchase saga's need to issue one scoped card."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from procuregraph.domain.payment.card_scope import CardScope


@dataclass(frozen=True)
class IssueCardRequest:
    """Everything an issuer needs for a single-use scoped card."""

    scope: CardScope
    display_name: str
    idempotency_key: str


@dataclass(frozen=True)
class IssuedCard:
    """The issuer's reference for a card; PAN/CVC never cross this boundary."""

    card_ref: str


class CardIssuancePort(Protocol):
    """Issues exactly one scoped card per allowed proposal."""

    async def issue_card(self, request: IssueCardRequest) -> IssuedCard:
        """Issue a card under the given scope; must honor the idempotency key."""
        ...

    async def find_issued_card(self, idempotency_key: str) -> IssuedCard | None:
        """Query-before-act: return the card a prior claim issued, or None if unknown.

        Resume after an ambiguous issuance calls this instead of re-issuing
        (design/04 Layer 3: never blind reissue).
        """
        ...
