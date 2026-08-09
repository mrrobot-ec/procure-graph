"""CardTransactionsQueryPort: reconciliation reads issuer-side transactions."""

from procuregraph.application.ports.card_transactions_query import (
    CardAuthStatus,
    CardTransaction,
    CardTransactionsQueryPort,
)
from tests.unit.application.fakes import FakeCardTransactions, Stores


async def test_the_fake_satisfies_the_protocol(stores: Stores) -> None:
    transaction = CardTransaction(
        auth_id="auth-1",
        merchant_id="legacybatch",
        amount_minor=1200,
        status=CardAuthStatus.SETTLED,
    )
    port: CardTransactionsQueryPort = FakeCardTransactions(stores, (transaction,))
    assert await port.list_transactions("card-1", CardAuthStatus.SETTLED) == (transaction,)
