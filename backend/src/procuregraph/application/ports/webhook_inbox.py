"""Transactional inbox and attempt-transition ports for authenticated webhooks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from procuregraph.application.ports.rain_webhook_verifier import WebhookEvent


class InboxDisposition(StrEnum):
    """Atomic inbox result for one authenticated event identity."""

    ACCEPTED = "accepted"
    REPROCESS = "reprocess"
    DUPLICATE = "duplicate"
    HASH_MISMATCH = "hash_mismatch"


@dataclass(frozen=True, slots=True)
class InboxClaim:
    """Inbox decision plus the prior hash for security-event evidence."""

    disposition: InboxDisposition
    existing_hash: str | None = None


class WebhookInboxPort(Protocol):
    """Persist and process authenticated events under payload-hash deduplication."""

    async def claim(self, event: WebhookEvent) -> InboxClaim:
        """Atomically accept, replay, or reject one complete event."""
        ...

    async def record_security_event(
        self, event_id: str, existing_hash: str, received_hash: str
    ) -> None:
        """Persist evidence that a duplicate event id changed payload."""
        ...


class WebhookAttemptTransitionsPort(Protocol):
    """Move a card's matching attempt toward reconciliation without regression."""

    async def nudge_reconciliation(self, card_ref: str) -> bool:
        """Return whether a nonterminal attempt advanced."""
        ...


__all__ = [
    "InboxClaim",
    "InboxDisposition",
    "WebhookAttemptTransitionsPort",
    "WebhookInboxPort",
]
