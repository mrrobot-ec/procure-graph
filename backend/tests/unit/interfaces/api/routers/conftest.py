"""Shared HTTP client construction for isolated router tests."""

from fastapi import APIRouter, FastAPI
from httpx import ASGITransport, AsyncClient


def client_for(router: APIRouter, **services: object) -> AsyncClient:
    application = FastAPI()
    application.include_router(router)
    for name, service in services.items():
        setattr(application.state, name, service)
    return AsyncClient(transport=ASGITransport(app=application), base_url="http://testserver")
