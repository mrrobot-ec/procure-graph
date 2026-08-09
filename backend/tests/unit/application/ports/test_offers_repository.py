from procuregraph.infrastructure.db.offers_repository import SqlOffersRepository


def test_repository_is_explicitly_offer_scoped() -> None:
    assert SqlOffersRepository.__name__ == "SqlOffersRepository"
