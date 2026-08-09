"""Public mutation authentication and documented read-only exemptions."""

from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from procuregraph.interfaces.api.app import create_app
from procuregraph.interfaces.api.auth import requires_api_auth


async def test_mutations_fail_closed_without_the_configured_secret() -> None:
    application = create_app()
    token = uuid4().hex
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        unconfigured = await client.post("/missions", json={"nl_request": "buy"})
        application.state.api_auth_secret = token
        missing = await client.post("/missions", json={"nl_request": "buy"})
        wrong = await client.post(
            "/missions",
            json={"nl_request": "buy"},
            headers={"Authorization": "Basic operator-secret"},
        )

    assert unconfigured.status_code == 503
    assert unconfigured.json()["error"]["code"] == "auth_not_configured"
    assert missing.status_code == wrong.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"


async def test_a_valid_bearer_reaches_the_mutation_route() -> None:
    application = create_app()
    token = uuid4().hex
    application.state.api_auth_secret = token
    application.state.mission_creator = object()
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/missions",
            json={"nl_request": "buy"},
            headers={"Authorization": f"Bearer {token}"},
        )

    # Missing Idempotency-Key proves the authenticated request reached FastAPI.
    assert response.status_code == 422


async def test_reads_health_metrics_and_sse_do_not_require_the_bearer() -> None:
    application = create_app()

    class MissingMission:
        async def get(self, mission_id: object) -> None:
            del mission_id

    application.state.mission_queries = MissingMission()
    transport = ASGITransport(app=application)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        health = await client.get("/healthz")
        mission_read = await client.get("/missions/00000000-0000-0000-0000-000000000001")
        sse_read = await client.get("/missions/00000000-0000-0000-0000-000000000001/events")
        metrics_read = await client.get("/metrics")

    assert health.status_code == 200
    assert all(
        response.status_code not in {401, 503}
        for response in (mission_read, sse_read, metrics_read)
    )


def test_only_public_application_mutations_use_the_operator_bearer() -> None:
    assert requires_api_auth("POST", "/missions")
    assert requires_api_auth("DELETE", "/agents/one")
    assert not requires_api_auth("GET", "/missions/one")
    assert not requires_api_auth("POST", "/webhooks/rain")
    assert not requires_api_auth("POST", "/mock-facilitator/settle")
