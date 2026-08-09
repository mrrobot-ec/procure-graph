from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.resources import SERVICE_NAME
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy.ext.asyncio import create_async_engine

from procuregraph.infrastructure.telemetry.config import TelemetryConfig
from procuregraph.infrastructure.telemetry.otel_runtime import OpenTelemetryRuntime


def _config() -> TelemetryConfig:
    return TelemetryConfig(
        service_name="mission-api",
        excluded_urls="metrics,healthz",
        langfuse_enabled=True,
    )


def test_provider_carries_the_configured_service_name() -> None:
    provider = OpenTelemetryRuntime().create_provider(_config())

    assert provider.resource.attributes[SERVICE_NAME] == "mission-api"


def test_provider_is_registered_globally(monkeypatch) -> None:
    registered: list[TracerProvider] = []
    provider = TracerProvider()
    monkeypatch.setattr(
        "procuregraph.infrastructure.telemetry.otel_runtime.trace.set_tracer_provider",
        registered.append,
    )

    OpenTelemetryRuntime().set_provider(provider)

    assert registered == [provider]


def test_langfuse_receives_the_registered_provider(monkeypatch) -> None:
    providers: list[TracerProvider] = []
    provider = TracerProvider()

    class FakeLangfuse:
        def __init__(self, *, tracer_provider: TracerProvider) -> None:
            providers.append(tracer_provider)

    monkeypatch.setattr("langfuse.Langfuse", FakeLangfuse)

    OpenTelemetryRuntime().initialize_langfuse(provider)

    assert providers == [provider]


def test_fastapi_is_instrumented_with_exclusions_and_provider(monkeypatch) -> None:
    calls: list[tuple[FastAPI, str, TracerProvider]] = []
    provider = TracerProvider()
    app = FastAPI()

    def instrument_app(
        actual_app: FastAPI,
        *,
        excluded_urls: str,
        tracer_provider: TracerProvider,
    ) -> None:
        calls.append((actual_app, excluded_urls, tracer_provider))

    monkeypatch.setattr(
        "opentelemetry.instrumentation.fastapi.FastAPIInstrumentor.instrument_app",
        instrument_app,
    )

    OpenTelemetryRuntime().instrument_fastapi(app, _config(), provider)

    assert calls == [(app, "metrics,healthz", provider)]


def test_metrics_are_exposed_outside_the_openapi_schema() -> None:
    app = FastAPI()
    OpenTelemetryRuntime().instrument_metrics(app)

    response = TestClient(app).get("/metrics")

    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert "/metrics" not in app.openapi()["paths"]


def test_httpx_is_instrumented_with_provider(monkeypatch) -> None:
    providers: list[TracerProvider] = []
    provider = TracerProvider()
    monkeypatch.setattr(
        "opentelemetry.instrumentation.httpx.HTTPXClientInstrumentor.instrument",
        lambda _self, *, tracer_provider: providers.append(tracer_provider),
    )

    OpenTelemetryRuntime().instrument_httpx(provider)

    assert providers == [provider]


def test_sqlalchemy_uses_the_async_engines_sync_engine(monkeypatch) -> None:
    calls: list[tuple[object, TracerProvider]] = []
    provider = TracerProvider()
    engine = create_async_engine("postgresql+psycopg://postgres@localhost/postgres")

    def instrument(
        _self: object,
        *,
        engine: object,
        tracer_provider: TracerProvider,
    ) -> None:
        calls.append((engine, tracer_provider))

    monkeypatch.setattr(
        "opentelemetry.instrumentation.sqlalchemy.SQLAlchemyInstrumentor.instrument",
        instrument,
    )

    OpenTelemetryRuntime().instrument_sqlalchemy(engine, provider)

    assert calls == [(engine.sync_engine, provider)]


def test_psycopg_is_instrumented_with_provider(monkeypatch) -> None:
    providers: list[TracerProvider] = []
    provider = TracerProvider()
    monkeypatch.setattr(
        "opentelemetry.instrumentation.psycopg.PsycopgInstrumentor.instrument",
        lambda _self, *, tracer_provider: providers.append(tracer_provider),
    )

    OpenTelemetryRuntime().instrument_psycopg(provider)

    assert providers == [provider]
