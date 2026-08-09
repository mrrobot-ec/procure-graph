from procuregraph.infrastructure.rails.x402.errors import (
    InvalidChallengeError,
    UnsupportedOfferError,
    X402AdapterError,
)


def test_wire_translation_errors_share_typed_adapter_root() -> None:
    assert isinstance(InvalidChallengeError("bad challenge"), X402AdapterError)
    assert isinstance(UnsupportedOfferError("bad offer"), X402AdapterError)
