"""Composition-installed service lookup."""

import pytest
from fastapi import FastAPI
from starlette.requests import Request

from procuregraph.interfaces.api.routers.dependencies import require_service
from procuregraph.interfaces.api.routers.errors import ApiError


def request_for(application: FastAPI) -> Request:
    return Request({"type": "http", "app": application})


def test_service_lookup_returns_installed_service() -> None:
    application = FastAPI()
    application.state.example = "service"
    assert require_service(request_for(application), "example") == "service"


def test_service_lookup_raises_typed_unavailable_error() -> None:
    with pytest.raises(ApiError) as raised:
        require_service(request_for(FastAPI()), "missing")
    assert raised.value.status_code == 503
