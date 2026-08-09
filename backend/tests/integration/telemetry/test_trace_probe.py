import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
import structlog
from httpx import ASGITransport, AsyncClient
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from procuregraph.infrastructure.telemetry.logging import configure_logging
from procuregraph.interfaces.api.app import create_app

pytestmark = pytest.mark.integration


@asynccontextmanager
async def _http_target() -> AsyncIterator[str]:
    async def respond(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(respond, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}/upstream"
    finally:
        server.close()
        await server.wait_closed()


def _span(spans: tuple[ReadableSpan, ...], kind: SpanKind) -> ReadableSpan:
    return next(span for span in spans if span.kind is kind)


async def test_request_correlates_fastapi_httpx_and_json_log(
    capsys: pytest.CaptureFixture[str],
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    application = create_app()
    configure_logging()

    async with _http_target() as target_url:

        @application.get("/telemetry-probe")
        async def telemetry_probe() -> dict[str, str]:
            async with httpx.AsyncClient() as upstream:
                response = await upstream.get(target_url)
            structlog.get_logger().info("telemetry.probe", upstream_status=response.status_code)
            return {"status": "ok"}

        FastAPIInstrumentor.instrument_app(application, tracer_provider=provider)
        httpx_instrumentor = HTTPXClientInstrumentor()
        httpx_instrumentor.instrument(tracer_provider=provider)
        try:
            async with AsyncClient(
                transport=ASGITransport(app=application),
                base_url="http://testserver",
            ) as client:
                response = await client.get("/telemetry-probe")
        finally:
            httpx_instrumentor.uninstrument()
            FastAPIInstrumentor.uninstrument_app(application)

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    spans = exporter.get_finished_spans()
    server_span = _span(spans, SpanKind.SERVER)
    client_span = _span(spans, SpanKind.CLIENT)
    payload = json.loads(capsys.readouterr().out)
    expected_trace_id = format(server_span.context.trace_id, "032x")

    assert server_span.instrumentation_scope.name == "opentelemetry.instrumentation.fastapi"
    assert client_span.instrumentation_scope.name == "opentelemetry.instrumentation.httpx"
    assert client_span.context.trace_id == server_span.context.trace_id
    assert payload["event"] == "telemetry.probe"
    assert payload["upstream_status"] == 200
    assert payload["trace_id"] == expected_trace_id
    provider.shutdown()
