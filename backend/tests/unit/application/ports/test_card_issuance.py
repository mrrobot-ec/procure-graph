"""CardIssuancePort: the fake satisfies it; the request carries the scope."""

from procuregraph.application.ports.card_issuance import CardIssuancePort, IssueCardRequest
from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.shared.money import Money
from tests.unit.application.fakes import FakeCardIssuance, Stores


async def test_the_fake_satisfies_the_protocol(stores: Stores) -> None:
    issuer: CardIssuancePort = FakeCardIssuance(stores)
    card = await issuer.issue_card(
        IssueCardRequest(
            scope=CardScope("legacybatch", Money(1200, "USD"), 20),
            display_name="op-1",
            idempotency_key="issue:p-1",
        )
    )
    assert card.card_ref == "card:issue:p-1"
    assert stores.call_log == ["cards.issue_card"]
