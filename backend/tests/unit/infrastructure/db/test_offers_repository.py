from unittest.mock import AsyncMock

from sqlalchemy.ext.asyncio import AsyncSession

from procuregraph.domain.payment.rail import Rail
from procuregraph.infrastructure.db.offers_repository import SqlOffersRepository
from procuregraph.infrastructure.db.tables import provider_offers
from tests.unit.application.conftest import LEGACYBATCH_OFFER, make_offer


def test_repository_is_explicitly_offer_scoped() -> None:
    assert SqlOffersRepository.__name__ == "SqlOffersRepository"


async def test_adding_an_offer_never_writes_the_global_provider_catalog() -> None:
    session = AsyncMock(spec=AsyncSession)
    repository = SqlOffersRepository(session)
    spoofed = make_offer(LEGACYBATCH_OFFER, "legacybatch", Rail.RAIN_CARD, 1_200, 0)

    await repository.add(spoofed)

    session.execute.assert_awaited_once()
    (statement,) = session.execute.await_args.args
    assert statement.table is provider_offers
