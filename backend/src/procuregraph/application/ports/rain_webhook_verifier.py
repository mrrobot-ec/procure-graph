"""RainWebhookVerifierPort: the webhook receiver's need to authenticate deliveries."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from procuregraph.application.ports.card_transactions_query import CardAuthStatus


@dataclass(frozen=True)
class WebhookAttemptTransition:
    """Issuer-neutral transaction evidence that should wake reconciliation."""

    card_ref: str
    auth_ref: str
    status: CardAuthStatus


@dataclass(frozen=True)
class WebhookEvent:
    """An authenticated, deduplicatable webhook delivery."""

    event_id: str
    kind: str
    payload_hash: str
    payload: Mapping[str, str]
    attempt_transition: WebhookAttemptTransition | None = None


class RainWebhookVerifierPort(Protocol):
    """Verifies a webhook delivery's signature and timestamp window."""

    async def verify(self, headers: Mapping[str, str], body: bytes) -> WebhookEvent:
        """Return the authenticated event or raise on an invalid signature/window."""
        ...
