import pytest
import structlog
from opentelemetry import trace
from starlette.types import Message, Receive, Scope, Send

from procuregraph.infrastructure.telemetry.correlation import CorrelationMiddleware


async def _receive() -> Message:
    return {"type": "http.disconnect"}


async def _send(_message: Message) -> None:
    return None


def _scope(
    scope_type: str = "http",
    headers: list[tuple[bytes, bytes]] | None = None,
) -> Scope:
    return {
        "type": scope_type,
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/missions/mission-1",
        "raw_path": b"/missions/mission-1",
        "query_string": b"",
        "root_path": "",
        "headers": headers or [],
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
        "state": {},
    }


class _RecordingSpan:
    def __init__(self) -> None:
        self.attributes: dict[str, str] = {}

    def set_attribute(self, name: str, value: str) -> None:
        self.attributes[name] = value


@pytest.mark.asyncio
async def test_request_ids_are_bound_to_logs_and_current_span(monkeypatch) -> None:
    seen_context: dict[str, object] = {}
    span = _RecordingSpan()

    async def app(_scope: Scope, _receive: Receive, _send: Send) -> None:
        seen_context.update(structlog.contextvars.get_contextvars())

    monkeypatch.setattr(trace, "get_current_span", lambda: span)
    middleware = CorrelationMiddleware(app)
    headers = [
        (b"x-mission-id", b"mission-1"),
        (b"x-task-id", b"task-2"),
        (b"x-payment-id", b"payment-3"),
    ]

    await middleware(_scope(headers=headers), _receive, _send)

    assert seen_context == {
        "mission_id": "mission-1",
        "task_id": "task-2",
        "payment_id": "payment-3",
    }
    assert span.attributes == {
        "procure.mission_id": "mission-1",
        "procure.task_id": "task-2",
        "procure.payment_id": "payment-3",
    }
    assert structlog.contextvars.get_contextvars() == {}


@pytest.mark.asyncio
async def test_blank_or_missing_ids_are_not_bound(monkeypatch) -> None:
    seen_context: dict[str, object] = {}
    span = _RecordingSpan()

    async def app(_scope: Scope, _receive: Receive, _send: Send) -> None:
        seen_context.update(structlog.contextvars.get_contextvars())

    monkeypatch.setattr(trace, "get_current_span", lambda: span)
    middleware = CorrelationMiddleware(app)

    await middleware(_scope(headers=[(b"x-mission-id", b"")]), _receive, _send)

    assert seen_context == {}
    assert span.attributes == {}


@pytest.mark.asyncio
async def test_non_request_scope_passes_through_without_rebinding() -> None:
    seen_context: dict[str, object] = {}
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(mission_id="outer-mission")

    async def app(_scope: Scope, _receive: Receive, _send: Send) -> None:
        seen_context.update(structlog.contextvars.get_contextvars())

    middleware = CorrelationMiddleware(app)

    await middleware(_scope(scope_type="lifespan"), _receive, _send)

    assert seen_context == {"mission_id": "outer-mission"}
    structlog.contextvars.clear_contextvars()


@pytest.mark.asyncio
async def test_context_is_cleared_when_downstream_raises() -> None:
    async def app(_scope: Scope, _receive: Receive, _send: Send) -> None:
        raise RuntimeError("downstream failed")

    middleware = CorrelationMiddleware(app)

    with pytest.raises(RuntimeError, match="downstream failed"):
        await middleware(
            _scope(headers=[(b"x-mission-id", b"mission-1")]),
            _receive,
            _send,
        )

    assert structlog.contextvars.get_contextvars() == {}
