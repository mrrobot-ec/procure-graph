"""Rail vocabulary mirrors the DB CHECK."""

from procuregraph.domain.payment.rail import Rail


def test_rails_are_the_canonical_lowercase_vocabulary() -> None:
    assert [r.value for r in Rail] == ["x402", "rain_card"]
