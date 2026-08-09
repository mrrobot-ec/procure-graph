"""Application resource lifecycle and edge wiring."""

from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Protocol, cast

import httpx
import structlog
from fastapi import FastAPI
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from procuregraph.application.payment.process_rain_webhook import ProcessRainWebhook
from procuregraph.composition.assembly import build_container
from procuregraph.composition.container import Container
from procuregraph.composition.routes import install_routes
from procuregraph.composition.settings import Settings
from procuregraph.infrastructure.db.webhook_inbox import PostgresWebhookInbox
from procuregraph.infrastructure.graph.savers import postgres_checkpointer
from procuregraph.infrastructure.jobs.payment_recovery import PaymentRecoveryWorker
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.rails.rain.live.factory import LiveRainPorts
from procuregraph.infrastructure.telemetry import (
    TelemetryConfig,
    bootstrap_telemetry,
    configure_logging,
)
from procuregraph.interfaces.api import webhooks

_logger = structlog.get_logger()


class TelemetryBootstrap(Protocol):
    def __call__(
        self, app: FastAPI, engine: AsyncEngine, config: TelemetryConfig
    ) -> TracerProvider: ...


DEFAULT_TELEMETRY_BOOTSTRAP = cast("TelemetryBootstrap", bootstrap_telemetry)


@dataclass(slots=True)
class ApplicationResources:
    container: Container
    _stack: AsyncExitStack

    async def close(self) -> None:
        await self._stack.aclose()


async def compose_application(
    app: FastAPI,
    settings: Settings,
    telemetry_bootstrap: TelemetryBootstrap = DEFAULT_TELEMETRY_BOOTSTRAP,
    metrics: PromptMetrics | None = None,
) -> ApplicationResources:
    configure_logging()
    stack = AsyncExitStack()
    engine = create_async_engine(settings.database_url)
    stack.push_async_callback(engine.dispose)
    _bootstrap_telemetry(app, engine, settings, telemetry_bootstrap)
    http = httpx.AsyncClient(timeout=30.0)
    await stack.enter_async_context(http)
    checkpointer = await stack.enter_async_context(
        postgres_checkpointer(settings.langgraph_database_url)
    )
    container = build_container(settings, engine, http, checkpointer, metrics)
    container.install(app)
    install_routes(app, container)
    inbox = PostgresWebhookInbox(container.sessions, ProcessRainWebhook())
    app.include_router(webhooks.build_rain_webhook_router(container.rain_verifier, inbox))
    sweep_stop = asyncio.Event()
    stack.push_async_callback(_close_live_rain, container.live_rain)
    recovery = PaymentRecoveryWorker.from_graph(
        container.sessions, inbox, container.graph_container
    )
    sweep_task = asyncio.create_task(recovery.run(sweep_stop))
    stack.push_async_callback(_stop_rain_sweep, sweep_stop, sweep_task)
    await container.broadcaster.start()
    stack.push_async_callback(container.broadcaster.stop)
    stack.push_async_callback(container.mission_runner.aclose)
    _logger.info("composition.ready", rung=settings.rung)
    return ApplicationResources(container, stack)


async def _stop_rain_sweep(stop: asyncio.Event, task: asyncio.Task[None]) -> None:
    stop.set()
    await task


async def _close_live_rain(live_rain: LiveRainPorts | None) -> None:
    if live_rain is not None:
        await live_rain.aclose()


def _bootstrap_telemetry(
    app: FastAPI,
    engine: AsyncEngine,
    settings: Settings,
    bootstrap: TelemetryBootstrap = DEFAULT_TELEMETRY_BOOTSTRAP,
) -> None:
    try:
        bootstrap(app, engine, settings.telemetry)
    except Exception as error:
        _logger.warning("telemetry.bootstrap_failed", error_type=type(error).__name__)
