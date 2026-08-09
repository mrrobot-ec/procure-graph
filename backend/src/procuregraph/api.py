"""Deployed ASGI edge: concrete composition and telemetry meet the HTTP interface here."""

from procuregraph.composition import Settings, compose_application
from procuregraph.infrastructure.telemetry import CorrelationMiddleware
from procuregraph.interfaces.api.app import create_app

app = create_app(compose_application, Settings.from_env)
app.add_middleware(CorrelationMiddleware)
