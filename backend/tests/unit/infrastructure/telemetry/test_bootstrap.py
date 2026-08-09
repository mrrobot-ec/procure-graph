from fastapi import FastAPI
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from procuregraph.infrastructure.telemetry.bootstrap import bootstrap_telemetry
from procuregraph.infrastructure.telemetry.config import TelemetryConfig


class _FakeRuntime:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.provider = TracerProvider()

    def create_provider(self, _config: TelemetryConfig) -> TracerProvider:
        self.events.append("provider.created")
        return self.provider

    def set_provider(self, _provider: TracerProvider) -> None:
        self.events.append("provider.set")

    def initialize_langfuse(self, _provider: TracerProvider) -> None:
        self.events.append("langfuse.initialized")

    def instrument_fastapi(
        self,
        _app: FastAPI,
        _config: TelemetryConfig,
        _provider: TracerProvider,
    ) -> None:
        self.events.append("fastapi.instrumented")

    def instrument_metrics(self, _app: FastAPI) -> None:
        self.events.append("metrics.instrumented")

    def instrument_httpx(self, _provider: TracerProvider) -> None:
        self.events.append("httpx.instrumented")

    def instrument_sqlalchemy(
        self,
        _engine: AsyncEngine,
        _provider: TracerProvider,
    ) -> None:
        self.events.append("sqlalchemy.instrumented")

    def instrument_psycopg(self, _provider: TracerProvider) -> None:
        self.events.append("psycopg.instrumented")


def _config(langfuse_enabled: bool) -> TelemetryConfig:
    return TelemetryConfig(
        service_name="procuregraph-api",
        excluded_urls="metrics,healthz",
        langfuse_enabled=langfuse_enabled,
    )


def test_bootstrap_orders_provider_before_langfuse_and_instrumentation() -> None:
    runtime = _FakeRuntime()
    engine = create_async_engine("postgresql+psycopg://postgres@localhost/postgres")

    provider = bootstrap_telemetry(FastAPI(), engine, _config(True), runtime)

    assert provider is runtime.provider
    assert runtime.events == [
        "provider.created",
        "provider.set",
        "langfuse.initialized",
        "fastapi.instrumented",
        "metrics.instrumented",
        "httpx.instrumented",
        "sqlalchemy.instrumented",
        "psycopg.instrumented",
    ]


def test_bootstrap_skips_langfuse_when_credentials_are_absent() -> None:
    runtime = _FakeRuntime()
    engine = create_async_engine("postgresql+psycopg://postgres@localhost/postgres")

    bootstrap_telemetry(FastAPI(), engine, _config(False), runtime)

    assert "langfuse.initialized" not in runtime.events
