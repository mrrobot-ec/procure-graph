"""CardLifecyclePort: freeze and retire with mandatory idempotency keys."""

from procuregraph.application.ports.card_lifecycle import CardLifecyclePort
from tests.unit.application.fakes import FakeCardLifecycle, Stores


async def test_the_fake_satisfies_the_protocol(stores: Stores) -> None:
    cards: CardLifecyclePort = FakeCardLifecycle(stores)
    await cards.freeze_card("card-1", "freeze:p-1")
    await cards.retire_card("card-1", "retire:p-1")
    assert isinstance(cards, FakeCardLifecycle)
    assert cards.frozen == [("card-1", "freeze:p-1")]
    assert cards.retired == [("card-1", "retire:p-1")]
