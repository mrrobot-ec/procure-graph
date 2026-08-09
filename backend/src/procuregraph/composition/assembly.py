"""Thin runtime-container assembly over capability-specific builders."""

from typing import cast
from uuid import UUID, uuid4

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from procuregraph.application.agents.activate_prompt_version import ActivatePromptVersion
from procuregraph.application.agents.create_agent import CreateAgent
from procuregraph.application.agents.generate_prompt_version import GeneratePromptVersion
from procuregraph.application.procurement.create_mission import CreateMission
from procuregraph.composition.container import Container
from procuregraph.composition.demo import DemoMissionGrantInitializer
from procuregraph.composition.events import build_events
from procuregraph.composition.graph import GraphAssemblyContext, build_graph_capability
from procuregraph.composition.llm import build_llm
from procuregraph.composition.queries import build_queries
from procuregraph.composition.rails import build_rails
from procuregraph.composition.settings import Settings
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.infrastructure.db.advisory_locks import PostgresMissionLocks
from procuregraph.infrastructure.db.mission_idempotency import SqlMissionIdempotency
from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from procuregraph.infrastructure.events.narration import (
    MissionNarrationProjector,
    SqlMissionNarrationStore,
)
from procuregraph.infrastructure.graph.api_adapters import GraphMissionControl, GraphMissionRunner
from procuregraph.infrastructure.graph.build import build_graph
from procuregraph.infrastructure.graph.runner import MissionRunner
from procuregraph.infrastructure.graph.single_flight import SingleFlight
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.llm.port_binding import LlmNarrator, LlmPromptGenerator
from procuregraph.infrastructure.rails.http_audition import HttpAuditionRunner
from procuregraph.infrastructure.seeds.clock import SystemClock
from procuregraph.infrastructure.seeds.hidden_sets import FileHiddenSets
from procuregraph.infrastructure.seeds.null_publisher import NullEventPublisher


class UuidGenerator:
    def new_id(self) -> UUID:
        return uuid4()


def build_container(
    settings: Settings,
    engine: AsyncEngine,
    http: httpx.AsyncClient,
    graph_checkpointer: object,
    metrics: PromptMetrics | None = None,
) -> Container:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    clock = SystemClock()
    ids: IdGenerator = UuidGenerator()
    publisher = NullEventPublisher()

    def uow() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessions)

    rails = build_rails(settings, sessions, http, ids, clock)
    hidden_sets = FileHiddenSets.from_fixtures()
    auditions = HttpAuditionRunner(http, clock)
    llm = build_llm(settings, metrics)
    queries = build_queries(sessions)
    graph_capability = build_graph_capability(
        GraphAssemblyContext(
            settings=settings,
            uow=uow,
            rails=rails,
            llm=llm,
            auditions=auditions,
            hidden_sets=hidden_sets,
            ids=ids,
            clock=clock,
            publisher=publisher,
            provider_evidence=queries.provider_evidence,
        )
    )
    graph = build_graph(graph_capability.container, checkpointer=cast("None", graph_checkpointer))
    mission_locks = PostgresMissionLocks(engine)
    runner = MissionRunner(graph, SingleFlight(mission_locks))
    narration = (
        MissionNarrationProjector(
            ledger=queries.ledger,
            narrator=LlmNarrator(llm, settings.schema_root),
            store=SqlMissionNarrationStore(sessions),
        )
        if settings.llm_is_live
        else None
    )
    events = build_events(settings, engine, narration)
    # The demo agent needs a labeled operator grant in every non-production
    # posture — both the mock-Rain demo and the live scoped-sandbox demo. Keying
    # this on mock-Rain alone left the full-live mission with no spend authority,
    # so the legitimate purchase blocked on agent_authority_inactive.
    demo_initializer = (
        DemoMissionGrantInitializer(uow, settings.demo_agent_id, clock)
        if settings.mock_rain_enabled or settings.rain_is_scoped_sandbox
        else None
    )
    return Container(
        settings=settings,
        engine=engine,
        sessions=sessions,
        graph_container=graph_capability.container,
        mission_runner=GraphMissionRunner(
            runner,
            queries.missions,
            queries.attack,
            mission_locks,
            attack_fixture_flags=(
                ()
                if settings.llm_is_live or settings.rain_is_scoped_sandbox
                else ("embedded_payment_instruction",)
            ),
        ),
        mission_control=GraphMissionControl(runner, queries.missions, queries.attack),
        mission_creator=CreateMission(
            idempotency=SqlMissionIdempotency(sessions),
            compiler=graph_capability.compile_mandate,
            queries=queries.missions,
            ids=ids,
            initializer=demo_initializer,
        ),
        mission_queries=queries.missions,
        ledger_queries=queries.ledger,
        prompt_queries=queries.prompts,
        provider_queries=queries.providers,
        agent_queries=queries.agents,
        agent_editor=queries.agent_editor,
        create_agent=CreateAgent(uow=uow, ids=ids, publisher=publisher),
        generate_prompt_version=GeneratePromptVersion(
            uow=uow, generator=LlmPromptGenerator(llm), ids=ids
        ),
        activate_prompt_version=ActivatePromptVersion(uow=uow, clock=clock, publisher=publisher),
        freeze_agent=graph_capability.freeze_agent,
        hub=events.hub,
        reader=events.reader,
        broadcaster=events.broadcaster,
        rain_store=rails.rain_store,
        merchant_http=rails.merchant_http,
        live_rain=rails.live_rain,
        rain_verifier=rails.rain_verifier,
        http=http,
    )
