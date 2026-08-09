from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Protocol

from fastapi import FastAPI

from procuregraph.interfaces.api.auth import ApiAuthMiddleware
from procuregraph.interfaces.api.routers import (
    agents_router,
    ledger_router,
    missions_router,
    prompt_versions_router,
    providers_router,
)


class _ApplicationResources(Protocol):
    async def close(self) -> None: ...


class _CompositionRoot[SettingsT](Protocol):
    async def __call__(self, app: FastAPI, settings: SettingsT) -> _ApplicationResources: ...


def create_app[SettingsT](
    composition_root: _CompositionRoot[SettingsT] | None = None,
    settings_factory: Callable[[], SettingsT] | None = None,
) -> FastAPI:
    """Create the thin HTTP boundary and own process resource lifetime."""

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if composition_root is None:
            yield
            return
        if settings_factory is None:
            raise RuntimeError("a settings factory is required with a composition root")
        resources = await composition_root(application, settings_factory())
        try:
            yield
        finally:
            await resources.close()

    application = FastAPI(
        title="ProcureGraph API",
        description=(
            "Public mutation routes require `Authorization: Bearer $API_AUTH_SECRET`. "
            "Read-only routes, health, metrics, and mission-event SSE are exempt; "
            "Rain webhooks use their signed-webhook verifier instead."
        ),
        lifespan=lifespan,
    )
    application.add_middleware(ApiAuthMiddleware)
    application.include_router(missions_router)
    application.include_router(agents_router)
    application.include_router(providers_router)
    application.include_router(ledger_router)
    application.include_router(prompt_versions_router)

    @application.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return application
