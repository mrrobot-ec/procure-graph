"""Error-envelope response helper."""

from procuregraph.interfaces.api.routers.errors import error_response


def test_error_response_serializes_the_stable_envelope() -> None:
    response = error_response(409, "conflict", "operation conflicted")
    assert response.status_code == 409
    assert response.body == b'{"error":{"code":"conflict","message":"operation conflicted"}}'
