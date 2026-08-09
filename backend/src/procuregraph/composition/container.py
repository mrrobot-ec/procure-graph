"""Runtime container model and API-state binding."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from procuregraph.application.agents.activate_prompt_version import ActivatePromptVersion
from procuregraph.application.agents.create_agent import CreateAgent
from procuregraph.application.agents.freeze_agent import FreezeAgent
from procuregraph.application.agents.generate_prompt_version import GeneratePromptVersion
from procuregraph.application.ports.rain_webhook_verifier import RainWebhookVerifierPort
from procuregraph.application.procurement.create_mission import CreateMission
from procuregraph.composition.settings import Settings
from procuregraph.infrastructure.db.agent_editor import SqlAgentEditor
from procuregraph.infrastructure.db.queries.agent_queries import SqlAgentQueries
from procuregraph.infrastructure.db.queries.ledger_queries import SqlLedgerQueries
from procuregraph.infrastructure.db.queries.mission_queries import SqlMissionQueries
from procuregraph.infrastructure.db.queries.prompt_queries import SqlPromptQueries
from procuregraph.infrastructure.db.queries.provider_queries import SqlProviderQueries
from procuregraph.infrastructure.events.broadcaster import EventBroadcaster
from procuregraph.infrastructure.events.hub import MissionEventHub
from procuregraph.infrastructure.events.projections import project
from procuregraph.infrastructure.events.reader import EventReader
from procuregraph.infrastructure.graph.api_adapters import GraphMissionControl, GraphMissionRunner
from procuregraph.infrastructure.graph.container import GraphContainer
from procuregraph.infrastructure.rails.rain.live.factory import LiveRainPorts
from procuregraph.infrastructure.rails.rain.merchant_http_adapter import MockMerchantHttpAdapter
from procuregraph.infrastructure.rails.rain.store import MockRainStore
from procuregraph.interfaces.api import sse

STATE_SERVICES: Final = (
    "mission_creator",
    "mission_runner",
    "mission_control",
    "mission_queries",
    "ledger_queries",
    "prompt_queries",
    "provider_queries",
    "agent_queries",
    "agent_editor",
    "create_agent",
    "generate_prompt_version",
    "activate_prompt_version",
    "freeze_agent",
)


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    graph_container: GraphContainer
    mission_runner: GraphMissionRunner
    mission_control: GraphMissionControl
    mission_creator: CreateMission
    mission_queries: SqlMissionQueries
    ledger_queries: SqlLedgerQueries
    prompt_queries: SqlPromptQueries
    provider_queries: SqlProviderQueries
    agent_queries: SqlAgentQueries
    agent_editor: SqlAgentEditor
    create_agent: CreateAgent
    generate_prompt_version: GeneratePromptVersion
    activate_prompt_version: ActivatePromptVersion
    freeze_agent: FreezeAgent
    hub: MissionEventHub
    reader: EventReader
    broadcaster: EventBroadcaster
    rain_store: MockRainStore
    merchant_http: MockMerchantHttpAdapter
    live_rain: LiveRainPorts | None
    rain_verifier: RainWebhookVerifierPort
    http: httpx.AsyncClient

    def install(self, app: FastAPI) -> None:
        app.state.api_auth_secret = self.settings.api_auth_secret
        for name in STATE_SERVICES:
            setattr(app.state, name, getattr(self, name))
        app.state.event_stream = sse.EventStreamState(
            hub=self.hub, replay=self.reader, project=project
        )
