"""Consistent error-envelope routing for expected and validation failures."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.responses import JSONResponse, Response

from procuregraph.interfaces.api.schemas.errors import ErrorBody, ErrorEnvelope


class ApiError(Exception):
    """An expected HTTP-boundary failure with a stable machine code."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class ErrorEnvelopeRoute(APIRoute):
    """Convert validation and expected failures to the shared error envelope."""

    # FastAPI fixes this override to Coroutine[Any, Any, Response] at its vendor boundary.
    def get_route_handler(
        self,
    ) -> Callable[[Request], Coroutine[Any, Any, Response]]:  # FastAPI vendor signature
        original = super().get_route_handler()

        async def enveloped(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError:
                return error_response(422, "validation_error", "request validation failed")
            except ApiError as error:
                return error_response(error.status_code, error.code, error.message)

        return enveloped


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    """Render one stable error response."""
    envelope = ErrorEnvelope(error=ErrorBody(code=code, message=message))
    return JSONResponse(envelope.model_dump(mode="json"), status_code=status_code)
