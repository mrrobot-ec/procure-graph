"""One behavioral contract exercised unchanged by mock and live Rain port bundles."""

import hashlib
from dataclasses import dataclass

import pytest

from procuregraph.application.ports.card_issuance import CardIssuancePort, IssueCardRequest
from procuregraph.application.ports.card_lifecycle import CardLifecyclePort
from procuregraph.application.ports.card_transactions_query import (
    CardAuthStatus,
    CardTransactionsQueryPort,
)
from procuregraph.application.ports.errors import CardRailError
from procuregraph.application.ports.rain_webhook_verifier import RainWebhookVerifierPort


@dataclass(frozen=True)
class RainPortContractBundle:
    issuance: CardIssuancePort
    lifecycle: CardLifecyclePort
    transactions: CardTransactionsQueryPort
    verifier: RainWebhookVerifierPort
    webhook_headers: dict[str, str]
    webhook_body: bytes


class RainPortContract:
    async def test_issuance_replays_and_is_queryable(
        self, rain_ports: RainPortContractBundle, card_request: IssueCardRequest
    ) -> None:
        first = await rain_ports.issuance.issue_card(card_request)
        replay = await rain_ports.issuance.issue_card(card_request)
        found = await rain_ports.issuance.find_issued_card(card_request.idempotency_key)

        assert replay == first
        assert found == first

    async def test_every_transaction_status_is_queryable(
        self, rain_ports: RainPortContractBundle, card_request: IssueCardRequest
    ) -> None:
        card = await rain_ports.issuance.issue_card(card_request)

        for status in CardAuthStatus:
            assert await rain_ports.transactions.list_transactions(card.card_ref, status) == ()

    async def test_lifecycle_mutations_are_keyed_and_replayable(
        self, rain_ports: RainPortContractBundle, card_request: IssueCardRequest
    ) -> None:
        card = await rain_ports.issuance.issue_card(card_request)
        await rain_ports.lifecycle.freeze_card(card.card_ref, "freeze-1")
        await rain_ports.lifecycle.freeze_card(card.card_ref, "freeze-1")
        await rain_ports.lifecycle.retire_card(card.card_ref, "retire-1")
        await rain_ports.lifecycle.retire_card(card.card_ref, "retire-1")

        with pytest.raises(CardRailError):
            await rain_ports.lifecycle.freeze_card(card.card_ref, "")

    async def test_webhook_verifier_returns_the_shared_event_shape(
        self, rain_ports: RainPortContractBundle
    ) -> None:
        event = await rain_ports.verifier.verify(
            rain_ports.webhook_headers, rain_ports.webhook_body
        )

        assert event.kind == "transaction/created"
        assert event.payload_hash == hashlib.sha256(rain_ports.webhook_body).hexdigest()
        assert event.payload["raw_body"] == rain_ports.webhook_body.decode()
