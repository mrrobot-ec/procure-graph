"""Typed constructors around FastAPI's untyped OpenAPI response metadata."""

from typing import Any

from pydantic import BaseModel

type OpenApiResponses = dict[int | str, dict[str, Any]]  # FastAPI vendor shape


def error_responses(model: type[BaseModel], *status_codes: int) -> OpenApiResponses:
    """Build the common response-model mapping accepted by FastAPI decorators."""
    return {status_code: {"model": model} for status_code in status_codes}


__all__ = ["OpenApiResponses", "error_responses"]
