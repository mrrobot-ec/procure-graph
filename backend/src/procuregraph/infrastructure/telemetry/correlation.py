import structlog
from opentelemetry import trace
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

_CORRELATION_HEADERS = {
    "mission_id": "x-mission-id",
    "task_id": "x-task-id",
    "payment_id": "x-payment-id",
}


class CorrelationMiddleware:
    """Bind request correlation IDs to logs and the active trace for one ASGI request."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self._app(scope, receive, send)
            return

        values = self._values_from_scope(scope)
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(**values)
        span = trace.get_current_span()
        for name, value in values.items():
            span.set_attribute(f"procure.{name}", value)

        try:
            await self._app(scope, receive, send)
        finally:
            structlog.contextvars.clear_contextvars()

    @staticmethod
    def _values_from_scope(scope: Scope) -> dict[str, str]:
        headers = Headers(scope=scope)
        return {
            name: value
            for name, header in _CORRELATION_HEADERS.items()
            if (value := headers.get(header))
        }
