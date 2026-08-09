"""Rain mock errors retain typed roots for boundary translation."""

from procuregraph.infrastructure.rails.rain.errors import (
    CardNotFoundError,
    RainMockError,
    WebhookSignatureError,
    WebhookVerificationError,
)


def test_error_hierarchy_is_typed() -> None:
    assert isinstance(CardNotFoundError("card"), RainMockError)
    assert isinstance(WebhookSignatureError("bad"), WebhookVerificationError)
    assert isinstance(WebhookSignatureError("bad"), ValueError)
