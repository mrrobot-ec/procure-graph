"""Wake rail reconciliation from an authenticated Rain transaction event."""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.rain_webhook_verifier import WebhookEvent
from procuregraph.application.ports.webhook_inbox import WebhookAttemptTransitionsPort


@dataclass(frozen=True, slots=True)
class ProcessRainWebhook:
    """Advance only the matching nonterminal attempt; terminal states never regress."""

    async def apply(self, event: WebhookEvent, attempts: WebhookAttemptTransitionsPort) -> bool:
        """Nudge reconciliation for transaction evidence and ignore other event kinds."""
        transition = event.attempt_transition
        if transition is None:
            return False
        return await attempts.nudge_reconciliation(transition.card_ref)


__all__ = ["ProcessRainWebhook"]
