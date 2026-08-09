from typing import TYPE_CHECKING

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from procuregraph.infrastructure.telemetry.config import TelemetryConfig

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncEngine


class OpenTelemetryRuntime:
    """Adapt OpenTelemetry and Langfuse SDK operations for process bootstrap."""

    def create_provider(self, config: TelemetryConfig) -> TracerProvider:
        """Create the single provider carrying the API service resource."""
        return TracerProvider(resource=Resource.create({"service.name": config.service_name}))

    def set_provider(self, provider: TracerProvider) -> None:
        """Register the provider before any exporter or instrumentor is initialized."""
        trace.set_tracer_provider(provider)

    def initialize_langfuse(self, provider: TracerProvider) -> None:
        """Attach Langfuse to the already-registered provider when configured."""
        from langfuse import Langfuse  # noqa: PLC0415 - optional SDK stays lazy.

        Langfuse(tracer_provider=provider)

    def instrument_fastapi(
        self,
        app: "FastAPI",
        config: TelemetryConfig,
        provider: TracerProvider,
    ) -> None:
        """Instrument inbound requests while excluding probe endpoints."""
        from opentelemetry.instrumentation.fastapi import (  # noqa: PLC0415 - optional SDK.
            FastAPIInstrumentor,
        )

        FastAPIInstrumentor.instrument_app(
            app,
            excluded_urls=config.excluded_urls,
            tracer_provider=provider,
        )

    def instrument_httpx(self, provider: TracerProvider) -> None:
        """Instrument outbound provider and payment HTTP calls."""
        from opentelemetry.instrumentation.httpx import (  # noqa: PLC0415 - optional SDK.
            HTTPXClientInstrumentor,
        )

        HTTPXClientInstrumentor().instrument(tracer_provider=provider)

    def instrument_metrics(self, app: "FastAPI") -> None:
        """Expose Prometheus request metrics without tracing probe endpoints."""
        from prometheus_fastapi_instrumentator import (  # noqa: PLC0415 - optional SDK.
            Instrumentator,
        )

        Instrumentator(excluded_handlers=["/metrics", "/healthz"]).instrument(app).expose(
            app,
            include_in_schema=False,
        )

    def instrument_sqlalchemy(
        self,
        engine: "AsyncEngine",
        provider: TracerProvider,
    ) -> None:
        """Instrument SQLAlchemy through the async engine's synchronous facade."""
        from opentelemetry.instrumentation.sqlalchemy import (  # noqa: PLC0415 - optional SDK.
            SQLAlchemyInstrumentor,
        )

        SQLAlchemyInstrumentor().instrument(
            engine=engine.sync_engine,
            tracer_provider=provider,
        )

    def instrument_psycopg(self, provider: TracerProvider) -> None:
        """Instrument the psycopg driver used by SQLAlchemy and LangGraph."""
        from opentelemetry.instrumentation.psycopg import (  # noqa: PLC0415 - optional SDK.
            PsycopgInstrumentor,
        )

        PsycopgInstrumentor().instrument(tracer_provider=provider)
