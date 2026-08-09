from typing import TYPE_CHECKING, Protocol

from opentelemetry.sdk.trace import TracerProvider

from procuregraph.infrastructure.telemetry.config import TelemetryConfig
from procuregraph.infrastructure.telemetry.otel_runtime import OpenTelemetryRuntime

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncEngine


class _TelemetryRuntime(Protocol):
    def create_provider(self, config: TelemetryConfig) -> TracerProvider: ...

    def set_provider(self, provider: TracerProvider) -> None: ...

    def initialize_langfuse(self, provider: TracerProvider) -> None: ...

    def instrument_fastapi(
        self,
        app: "FastAPI",
        config: TelemetryConfig,
        provider: TracerProvider,
    ) -> None: ...

    def instrument_metrics(self, app: "FastAPI") -> None: ...

    def instrument_httpx(self, provider: TracerProvider) -> None: ...

    def instrument_sqlalchemy(
        self,
        engine: "AsyncEngine",
        provider: TracerProvider,
    ) -> None: ...

    def instrument_psycopg(self, provider: TracerProvider) -> None: ...


def bootstrap_telemetry(
    app: "FastAPI",
    sqlalchemy_engine: "AsyncEngine",
    config: TelemetryConfig,
    runtime: _TelemetryRuntime | None = None,
) -> TracerProvider:
    """Install one provider before Langfuse and all automatic instrumentation."""
    active_runtime = OpenTelemetryRuntime() if runtime is None else runtime
    provider = active_runtime.create_provider(config)
    active_runtime.set_provider(provider)
    if config.langfuse_enabled:
        active_runtime.initialize_langfuse(provider)
    active_runtime.instrument_fastapi(app, config, provider)
    active_runtime.instrument_metrics(app)
    active_runtime.instrument_httpx(provider)
    active_runtime.instrument_sqlalchemy(sqlalchemy_engine, provider)
    active_runtime.instrument_psycopg(provider)
    return provider
