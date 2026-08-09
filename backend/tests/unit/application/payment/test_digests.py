"""Payment digests are deterministic and content-sensitive."""

from procuregraph.application.payment.digests import merchant_amount_digest, request_digest
from procuregraph.domain.shared.money import Money


def test_the_merchant_amount_digest_pins_merchant_and_amount() -> None:
    base = merchant_amount_digest("legacybatch", Money(1200, "USD"))
    assert base == merchant_amount_digest("legacybatch", Money(1200, "USD"))
    assert base != merchant_amount_digest("giftcardhub", Money(1200, "USD"))
    assert base != merchant_amount_digest("legacybatch", Money(1201, "USD"))


def test_request_digests_are_order_insensitive_and_content_sensitive() -> None:
    assert request_digest({"a": 1, "b": 2}) == request_digest({"b": 2, "a": 1})
    assert request_digest({"a": 1}) != request_digest({"a": 2})
    assert len(request_digest({"a": 1})) == 64
