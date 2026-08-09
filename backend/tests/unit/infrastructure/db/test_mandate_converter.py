from procuregraph.infrastructure.db import mandate_converter
from tests.unit.infrastructure.db.conftest import mandate


def test_mandate_round_trip() -> None:
    source = mandate()
    assert mandate_converter.to_domain(mandate_converter.from_domain(source)) == source
