"""Provider checkout value objects separate transport input from untrusted output."""

from procuregraph.application.ports.provider_checkout import (
    ProviderCheckoutRequest,
    ProviderCheckoutResult,
)


def test_checkout_value_objects_keep_the_response_out_of_the_request() -> None:
    request = ProviderCheckoutRequest("https://provider.test/checkout", "card-1", "attempt:1")
    result = ProviderCheckoutResult("auth-1", {"notes": "untrusted"})

    assert request.credential_ref == "card-1"
    assert not hasattr(request, "response_body")
    assert result.response_body == {"notes": "untrusted"}
