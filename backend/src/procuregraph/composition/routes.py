"""Route mounting that requires constructed infrastructure."""

from fastapi import FastAPI

from procuregraph.composition.container import Container
from procuregraph.composition.settings import MOCK_FACILITATOR_PATH
from procuregraph.infrastructure.rails.x402.mock_facilitator import LocalMockFacilitator
from procuregraph.interfaces.api import sse, webhooks


def install_routes(app: FastAPI, container: Container) -> None:
    app.include_router(sse.router)
    if container.settings.mock_rain_enabled:
        app.include_router(webhooks.build_mock_rain_router(container.merchant_http))
    if not container.settings.x402_live:
        app.mount(MOCK_FACILITATOR_PATH, LocalMockFacilitator())
