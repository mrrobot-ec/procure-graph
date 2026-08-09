"""Rain webhook processing wakes reconciliation without interpreting vendor fields."""

from procuregraph.application.payment.process_rain_webhook import ProcessRainWebhook
from procuregraph.application.ports.card_transactions_query import CardAuthStatus
from procuregraph.application.ports.rain_webhook_verifier import (
    WebhookAttemptTransition,
    WebhookEvent,
)


class FakeTransitions:
    def __init__(self, advanced: bool = True) -> None:
        self.advanced = advanced
        self.card_refs: list[str] = []

    async def nudge_reconciliation(self, card_ref: str) -> bool:
        self.card_refs.append(card_ref)
        return self.advanced


async def test_transaction_event_nudges_the_matching_card_attempt() -> None:
    transitions = FakeTransitions()
    event = WebhookEvent(
        "wh-1",
        "transaction/updated",
        "hash",
        {"raw_body": "{}"},
        WebhookAttemptTransition("card-1", "auth-1", CardAuthStatus.SETTLED),
    )

    assert await ProcessRainWebhook().apply(event, transitions) is True
    assert transitions.card_refs == ["card-1"]


async def test_nontransaction_event_is_a_noop() -> None:
    transitions = FakeTransitions()
    event = WebhookEvent("wh-1", "card/updated", "hash", {"raw_body": "{}"})

    assert await ProcessRainWebhook().apply(event, transitions) is False
    assert transitions.card_refs == []
