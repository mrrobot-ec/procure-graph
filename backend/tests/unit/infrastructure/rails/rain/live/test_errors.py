"""Live Rain failures retain a useful typed error envelope."""

from procuregraph.infrastructure.rails.rain.live.errors import (
    RainApiError,
    RainLiveError,
    RainProtocolError,
    RainTransportError,
)


def test_api_error_string_contains_the_definitive_response() -> None:
    error = RainApiError(401, "Unauthorized", "Invalid api key")

    assert str(error) == "Rain API 401 Unauthorized: Invalid api key"
    assert isinstance(error, RainLiveError)
    assert issubclass(RainTransportError, RainLiveError)
    assert issubclass(RainProtocolError, ValueError)
