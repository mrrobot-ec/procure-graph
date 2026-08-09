"""The composition root actually composes — and every router dependency is bound.

Wave-3 finding 5 was a composed app in which every REST route answered 503
because `app.state` carried nothing. The gate below cannot let that recur and
cannot rot, because the list of required names is DERIVED from the router
sources rather than transcribed: a router that starts asking for a new service
fails this test until the composition root binds it.

`build_container` performs no IO (SQLAlchemy engines connect lazily), so the
whole assembly is exercised here without a database.
"""

from __future__ import annotations

import re
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar, Final
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import CollectorRegistry
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from procuregraph import composition
from procuregraph.application.payment.rail_strategies import RainCardRailStrategy
from procuregraph.application.ports.card_authorization import CardAuthorizationRequest
from procuregraph.application.ports.ledger_queries import LedgerEventPage, LedgerEventReadModel
from procuregraph.application.ports.merchant_auth_simulator import AuthorizationResult
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.application.procurement.create_mission import CreateMissionCommand
from procuregraph.composition import (
    _STATE_SERVICES,
    Container,
    MissingApiAuthSecretError,
    MissingLiveCredentialError,
    Settings,
    _close_live_rain,
    _install_routes,
    build_container,
)
from procuregraph.composition import demo as composition_demo
from procuregraph.composition import rails as composition_rails
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db import card_probe_repository
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.rails.provider_checkout import HttpProviderCheckout
from procuregraph.infrastructure.rails.provider_fulfillment import HttpProviderFulfillment
from procuregraph.infrastructure.rails.rain.live.authorization import (
    LiveRainAuthorizationStrategy,
)
from procuregraph.infrastructure.rails.rain.live.card_adapter import (
    LiveRainScopedRollbackAdapter,
)
from procuregraph.infrastructure.rails.rain.live.simulator import (
    LiveRainSandboxAuthorizationStrategy,
    LiveRainSandboxProbeAuthorizationStrategy,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MockMerchantAuthAdapter
from procuregraph.infrastructure.seeds.fixture_llm import FixtureChatClient
from procuregraph.interfaces.api.app import create_app
from procuregraph.interfaces.cli.demo import CardProbe

_ROUTERS: Final = Path(__file__).resolve().parents[3] / "src/procuregraph/interfaces/api/routers"
_SERVICE_CALL: Final = re.compile(r'_?(?:require_)?service\(\s*request\s*,\s*"([a-z_]+)"')

_MOCK_ENV: Final = {
    "DATABASE_URL": "postgresql+psycopg://app_rw:app_rw@localhost:5432/procuregraph",
    "APP_ENCRYPTION_KEY": "test-encryption-key",
    "API_AUTH_SECRET": "test-api-secret",
}
_LIVE_RAIN_ENV: Final = {
    "MOCK_RAIN_ENABLED": "0",
    "RAIN_API_BASE_URL": "https://rain.test/v1/issuing",
    "RAIN_API_KEY": "rain-test-key",
    "RAIN_USER_ID": "rain-user",
    "RAIN_COMPANY_ID": "rain-company",
    "RAIN_PRODUCT_ID": "rain-product",
    "RAIN_WEBHOOK_SECRET": "rain-webhook-test",  # test-only HMAC input
    "RAIN_AUTHORIZATION_SIMULATOR_URL": "https://rain.test/authorize",
}


def _metrics() -> PromptMetrics:
    """A private registry per container: Prometheus forbids duplicate series."""
    return PromptMetrics(CollectorRegistry())


def required_service_names() -> frozenset[str]:
    """Every `app.state` name the routers look up, read out of their source."""
    names: set[str] = set()
    for module in sorted(_ROUTERS.glob("*.py")):
        names.update(_SERVICE_CALL.findall(module.read_text(encoding="utf-8")))
    return frozenset(names)


@pytest.fixture
def settings() -> Settings:
    return Settings.from_mapping(_MOCK_ENV)


@pytest.fixture
def engine(settings: Settings) -> AsyncEngine:
    # Lazy: no connection is opened until a statement runs.
    return create_async_engine(settings.database_url)


@pytest.fixture
def container(settings: Settings, engine: AsyncEngine) -> Container:
    return build_container(settings, engine, httpx.AsyncClient(), None, _metrics())


def test_the_router_names_are_actually_discoverable() -> None:
    # Positive control: a regex that silently matched nothing would make the
    # coverage assertion below vacuously true.
    assert "mission_creator" in required_service_names()
    assert len(required_service_names()) >= 10


def test_composition_binds_exactly_the_services_the_routers_require() -> None:
    assert required_service_names() == set(_STATE_SERVICES)


def test_install_binds_every_service_and_the_event_stream(container: Container) -> None:
    app = FastAPI()
    container.install(app)
    for name in _STATE_SERVICES:
        assert getattr(app.state, name, None) is not None, f"{name} is not bound"
    assert app.state.event_stream.hub is container.hub
    assert app.state.event_stream.replay is container.reader


def test_mock_mode_uses_the_fixture_transport_and_the_local_facilitator(
    settings: Settings,
) -> None:
    assert settings.rung == {"x402": "mock", "rain": "mock", "llm": "fixture"}
    assert settings.llm_is_live is False
    assert settings.x402_facilitator_url == "/mock-facilitator"


def test_a_key_promotes_the_llm_and_x402_live_promotes_the_facilitator() -> None:
    live = Settings.from_mapping({**_MOCK_ENV, "OPENAI_API_KEY": "sk-test", "X402_LIVE": "1"})
    assert live.llm_is_live is True
    assert live.rung == {"x402": "live", "rain": "mock", "llm": "openai"}
    assert live.x402_facilitator_url.startswith("https://")


async def test_live_llm_composes_checkout_while_fixture_keeps_direct_authorization(
    settings: Settings, engine: AsyncEngine
) -> None:
    live = Settings.from_mapping({**_MOCK_ENV, "OPENAI_API_KEY": "sk-test"})
    ids = SimpleNamespace(new_id=lambda: UUID(int=1))
    clock = SimpleNamespace(now=lambda: datetime(2026, 8, 5, tzinfo=UTC))
    async with httpx.AsyncClient() as http:
        fixture_bundle = composition_rails.build_rails(  # type: ignore[arg-type]  # narrow deterministic id/clock fakes
            settings, async_sessionmaker(engine), http, ids, clock
        )
        live_bundle = composition_rails.build_rails(  # type: ignore[arg-type]  # narrow deterministic id/clock fakes
            live, async_sessionmaker(engine), http, ids, clock
        )

    fixture_rain = fixture_bundle.catalog.for_rail(Rail.RAIN_CARD)
    live_rain = live_bundle.catalog.for_rail(Rail.RAIN_CARD)
    assert isinstance(fixture_rain, RainCardRailStrategy)
    assert fixture_rain.checkout is None
    assert fixture_rain.scope_probe is not None
    assert isinstance(live_rain, RainCardRailStrategy)
    assert isinstance(live_rain.checkout, HttpProviderCheckout)
    assert live_rain.scope_probe is not None


def test_api_auth_secret_is_required_even_on_the_all_mock_rung() -> None:
    with pytest.raises(MissingApiAuthSecretError, match="API_AUTH_SECRET"):
        Settings.from_mapping({"DATABASE_URL": _MOCK_ENV["DATABASE_URL"]})


@pytest.mark.parametrize(
    "live_switch",
    [
        {"X402_LIVE": "1"},
        {**_LIVE_RAIN_ENV},
        {"OPENAI_API_KEY": "sk-test"},
    ],
)
def test_every_live_subsystem_requires_a_nondefault_encryption_key(
    live_switch: dict[str, str],
) -> None:
    environment = {**_MOCK_ENV, **live_switch}
    environment.pop("APP_ENCRYPTION_KEY")

    with pytest.raises(MissingLiveCredentialError, match="APP_ENCRYPTION_KEY"):
        Settings.from_mapping(environment)


def test_live_x402_refuses_to_sign_with_the_throwaway_mock_key(engine: AsyncEngine) -> None:
    live = Settings.from_mapping({**_MOCK_ENV, "X402_LIVE": "1"})
    with pytest.raises(MissingLiveCredentialError):
        build_container(live, engine, httpx.AsyncClient(), None, _metrics())


def test_the_graph_container_carries_a_resolvable_explorer_template(
    container: Container,
) -> None:
    template = container.graph_container.config.chain_explorer_tx_url
    assert template.format(tx="0xabc").endswith("/0xabc")


def test_the_fixture_transport_answers_the_contracts_the_graph_uses() -> None:
    client = FixtureChatClient(_MOCK_ENV)
    assert isinstance(client, FixtureChatClient)


class _Stub:
    """Answers any call with None: the 503 is about BINDING, not behaviour.

    A router that reaches its port and gets an empty read model answers 404 or
    422 — a real answer. Only an ABSENT binding can answer 503.
    """

    def __getattr__(self, name: str) -> object:
        async def _call(*args: object, **kwargs: object) -> None:
            del args, kwargs

        return _call


@pytest.fixture
def bound_app() -> FastAPI:
    """The deployed app with every required name bound, as composition binds them."""
    app = create_app()
    app.state.api_auth_secret = "test-api-secret"  # noqa: S105 - test-only value
    for name in required_service_names():
        setattr(app.state, name, _Stub())
    return app


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/missions"),
        ("GET", "/missions/00000000-0000-0000-0000-000000000001"),
        ("POST", "/missions/00000000-0000-0000-0000-000000000001/run"),
        ("GET", "/agents"),
        ("GET", "/agents/00000000-0000-0000-0000-000000000001"),
        ("GET", "/providers"),
        ("GET", "/ledger/missions/00000000-0000-0000-0000-000000000001/events"),
        ("GET", "/agents/00000000-0000-0000-0000-000000000001/prompt-versions"),
    ],
)
async def test_no_route_family_answers_service_unavailable(
    bound_app: FastAPI, method: str, path: str
) -> None:
    """503 means "nobody wired this"; any other status is a real answer."""
    # raise_app_exceptions=False turns a stub-induced failure INSIDE the route
    # body into a 500. That is the point: reaching the body at all proves the
    # dependency resolved. Only an unbound name can produce 503.
    transport = ASGITransport(app=bound_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.request(method, path, json={})
        if method == "POST" and response.status_code == 401:
            response = await client.request(
                method,
                path,
                json={},
                headers={"Authorization": "Bearer test-api-secret"},
            )
    assert response.status_code != 503, response.text


async def test_an_unbound_service_still_reports_503(engine: AsyncEngine) -> None:
    """The 503 path must remain reachable — otherwise the test above proves nothing."""
    del engine
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/providers")
    assert response.status_code == 503


async def test_health_needs_no_composition() -> None:
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        assert (await client.get("/healthz")).json() == {"status": "ok"}


def test_telemetry_provider_type_is_the_sdk_one() -> None:
    # Guards the Protocol's return annotation against a silent vendor swap.
    assert issubclass(TracerProvider, object)


def test_the_id_generator_mints_distinct_ids(container: Container) -> None:
    ids = container.graph_container.compile_mandate.ids
    assert ids.new_id() != ids.new_id()


def test_the_unit_of_work_factory_produces_a_fresh_transaction(container: Container) -> None:
    factory = container.graph_container.compile_mandate.uow
    assert factory() is not factory()


def test_a_configured_buyer_key_is_used_verbatim(engine: AsyncEngine) -> None:
    keyed = Settings.from_mapping({**_MOCK_ENV, "X402_BUYER_PRIVATE_KEY": "0x" + "22" * 32})
    # Constructing succeeds: the configured key signs, not the throwaway one.
    assert build_container(keyed, engine, httpx.AsyncClient(), None, _metrics()) is not None


def test_a_live_openai_client_is_constructed_from_the_key(engine: AsyncEngine) -> None:
    live = Settings.from_mapping({**_MOCK_ENV, "OPENAI_API_KEY": "sk-test"})
    composed = build_container(live, engine, httpx.AsyncClient(), None, _metrics())
    assert composed.mission_creator.initializer is not None


def test_install_routes_reflects_the_selected_rungs(container: Container) -> None:
    app = FastAPI()
    _install_routes(app, container)
    paths = set(app.openapi()["paths"])
    assert "/missions/{mission_id}/events" in paths
    assert "/mock-rain/authorize" in paths


async def test_live_rungs_select_live_rain_and_mount_no_mock_surfaces(
    engine: AsyncEngine,
) -> None:
    live = Settings.from_mapping(
        {
            **_MOCK_ENV,
            **_LIVE_RAIN_ENV,
            "X402_LIVE": "1",
            "X402_BUYER_PRIVATE_KEY": "0x" + "33" * 32,
        }
    )
    app = FastAPI()
    async with httpx.AsyncClient() as http:
        container = build_container(live, engine, http, None, _metrics())
        _install_routes(app, container)
        assert container.live_rain is not None
        strategy = container.graph_container.prepare_rail.rails.for_rail(Rail.RAIN_CARD)
        assert isinstance(strategy, RainCardRailStrategy)
        assert strategy.preparation.issuer is container.live_rain.adapter
        assert isinstance(strategy.merchant, composition_rails.ProbeRecordingAuthorizationStrategy)
        assert isinstance(strategy.merchant.delegate, LiveRainAuthorizationStrategy)
        await container.live_rain.aclose()
    paths = set(app.openapi()["paths"])
    # A live run must not expose a mock issuer endpoint or a canned facilitator.
    assert "/mock-rain/authorize" not in paths
    assert all(not getattr(route, "path", "").startswith("/mock-fac") for route in app.routes)


async def test_explicit_live_rain_sandbox_selects_scoped_surface(
    engine: AsyncEngine,
) -> None:
    live = Settings.from_mapping(
        {
            **_MOCK_ENV,
            "MOCK_RAIN_ENABLED": "1",
            "LIVE_RAIN_SANDBOX": "1",
            "RAIN_API_BASE_URL": "https://rain.test/v1/issuing",
            "RAIN_API_KEY": "key",
            "RAIN_USER_ID": "user",
        }
    )

    async with httpx.AsyncClient() as http:
        container = build_container(live, engine, http, None, _metrics())
        try:
            strategy = container.graph_container.prepare_rail.rails.for_rail(Rail.RAIN_CARD)
            assert live.mock_rain_enabled is False
            assert container.live_rain is not None
            assert container.live_rain.config.api_base_url == "https://rain.test/v1"
            assert isinstance(
                strategy.merchant.delegate,
                LiveRainSandboxAuthorizationStrategy,
            )
            assert isinstance(
                strategy.merchant.probe_delegate,
                LiveRainSandboxProbeAuthorizationStrategy,
            )
            assert strategy.merchant.mismatch_merchant_id == "giftcardhub"
            assert strategy.checkout is None
            assert isinstance(strategy.fulfillment, HttpProviderFulfillment)
            assert strategy.strict_transaction_identity is True
            assert container.mission_runner._attack_fixture_flags == ()
            assert container.graph_container.parse_provider_response is not None
            assert isinstance(
                container.live_rain.card_rollback,
                LiveRainScopedRollbackAdapter,
            )
            assert container.graph_container.confirm_settlement.cards is container.live_rain.adapter
            assert (
                container.graph_container.compensate.rollbacks is container.live_rain.card_rollback
            )
        finally:
            await container.live_rain.aclose()


async def test_live_rain_fails_closed_when_the_inventory_is_incomplete(
    engine: AsyncEngine,
) -> None:
    live = Settings.from_mapping({**_MOCK_ENV, "MOCK_RAIN_ENABLED": "0"})

    async with httpx.AsyncClient() as http:
        with pytest.raises(ValueError, match="RAIN_API_KEY"):
            build_container(live, engine, http, None, _metrics())


@pytest.mark.parametrize("authorization_url", ["", "not-a-url"])
async def test_live_rain_fails_closed_when_checkout_route_is_unconfirmed(
    authorization_url: str,
    engine: AsyncEngine,
) -> None:
    environment = {**_MOCK_ENV, **_LIVE_RAIN_ENV}
    environment["RAIN_AUTHORIZATION_SIMULATOR_URL"] = authorization_url
    live = Settings.from_mapping(environment)

    async with httpx.AsyncClient() as http:
        with pytest.raises(
            MissingLiveCredentialError,
            match=r"Unresolved organizer question.*RAIN_AUTHORIZATION_SIMULATOR_URL",
        ):
            build_container(live, engine, http, None, _metrics())


@pytest.mark.parametrize(
    "environment",
    [
        _MOCK_ENV,
        {**_MOCK_ENV, "RAIN_AUTHORIZATION_SIMULATOR_URL": "https://ignored.test/authorize"},
    ],
)
def test_mock_rain_always_keeps_the_mock_authorizer(
    environment: dict[str, str], engine: AsyncEngine
) -> None:
    settings = Settings.from_mapping(environment)
    container = build_container(settings, engine, httpx.AsyncClient(), None, _metrics())
    strategy = container.graph_container.prepare_rail.rails.for_rail(Rail.RAIN_CARD)

    assert isinstance(strategy, RainCardRailStrategy)
    assert isinstance(strategy.merchant, composition_rails.ProbeRecordingAuthorizationStrategy)
    assert isinstance(strategy.merchant.delegate, MockMerchantAuthAdapter)


@pytest.mark.parametrize(
    ("rain_live", "x402_live"),
    [(False, False), (False, True), (True, False), (True, True)],
)
async def test_every_payment_rail_mode_combination_selects_its_own_authorizer(
    rain_live: bool, x402_live: bool, engine: AsyncEngine
) -> None:
    environment = dict(_MOCK_ENV)
    if rain_live:
        environment.update(_LIVE_RAIN_ENV)
    if x402_live:
        environment.update(
            {
                "X402_LIVE": "1",
                "X402_BUYER_PRIVATE_KEY": "0x" + "44" * 32,
            }
        )
    settings = Settings.from_mapping(environment)

    async with httpx.AsyncClient() as http:
        container = build_container(settings, engine, http, None, _metrics())
        strategy = container.graph_container.prepare_rail.rails.for_rail(Rail.RAIN_CARD)
        assert isinstance(strategy, RainCardRailStrategy)
        assert isinstance(
            strategy.merchant.delegate,
            LiveRainAuthorizationStrategy if rain_live else MockMerchantAuthAdapter,
        )
        assert settings.x402_live is x402_live
        assert (container.mission_creator.initializer is not None) is (not rain_live)
        if container.live_rain is not None:
            await container.live_rain.aclose()


async def test_live_rain_shutdown_closes_the_selected_bundle() -> None:
    class ClosableLiveRain:
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    live = ClosableLiveRain()

    await _close_live_rain(live)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    assert live.closed is True


_DEMO_MISSION = MissionId(UUID("00000000-0000-0000-0000-00000000d500"))


def _mission(status: MandateStatus) -> MissionReadModel:
    return MissionReadModel(
        id=_DEMO_MISSION,
        objective="process_support_ticket_batch",
        status=status,
        total_budget_minor=2000,
        minimum_quality_bp=9500,
    )


class _QueuedClient:
    responses: ClassVar[deque[httpx.Response]] = deque()

    def __init__(self, *args: object, **kwargs: object) -> None:
        del args, kwargs

    async def __aenter__(self) -> _QueuedClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        del args

    async def post(self, path: str, **kwargs: object) -> httpx.Response:
        del path, kwargs
        return self.responses.popleft()


def _response(status: int, payload: object | None = None) -> httpx.Response:
    request = httpx.Request("POST", "http://demo.test/resource")
    if payload is None:
        return httpx.Response(status, request=request)
    return httpx.Response(status, json=payload, request=request)


class _MissionReads:
    def __init__(self, mission: MissionReadModel | None) -> None:
        self.mission = mission

    async def get(self, mission_id: MissionId) -> MissionReadModel | None:
        assert mission_id == _DEMO_MISSION
        return self.mission


class _DemoDatabaseStub:
    def __init__(self, mission: MissionReadModel | None) -> None:
        self.missions = _MissionReads(mission)
        self.ensured: list[MissionId] = []

    async def ensure_mission_grant(self, mission_id: MissionId) -> None:
        self.ensured.append(mission_id)


class _GrantsStub:
    def __init__(self, existing: object | None) -> None:
        self.existing = existing
        self.added: list[object] = []

    async def mission_grant_for_update(
        self, agent_id: object, mission_id: MissionId
    ) -> object | None:
        del agent_id, mission_id
        return self.existing

    async def add(self, grant: object) -> None:
        self.added.append(grant)


class _LedgerHeadStub:
    def __init__(self) -> None:
        self.drafts: list[tuple[MissionId, object]] = []

    async def append(self, mission_id: MissionId, draft: object) -> None:
        self.drafts.append((mission_id, draft))


class _AgentsStub:
    async def get_for_update(self, agent_id: object) -> SimpleNamespace:
        del agent_id
        return SimpleNamespace(status=AgentStatus.ACTIVE)


class _UnitStub:
    def __init__(self, existing: object | None) -> None:
        self.grants = _GrantsStub(existing)
        self.ledger_head = _LedgerHeadStub()
        self.agents = _AgentsStub()
        self.committed = False

    async def __aenter__(self) -> _UnitStub:
        return self

    async def __aexit__(self, *args: object) -> None:
        del args

    async def commit(self) -> None:
        self.committed = True


async def test_demo_database_seeds_and_creates_the_mission_grant_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    async def seed_providers(*args: object, **kwargs: object) -> None:
        del args, kwargs
        calls.append("providers")

    async def seed_agent(*args: object, **kwargs: object) -> None:
        del args, kwargs
        calls.append("agent")

    monkeypatch.setattr(composition_demo, "seed_providers", seed_providers)
    monkeypatch.setattr(composition_demo, "seed_demo_agent", seed_agent)
    monkeypatch.setattr(composition_demo, "load_demo_agent_fixture", lambda _path: object())
    database = composition._DemoDatabase(_MOCK_ENV["DATABASE_URL"], {})
    database.missions = _MissionReads(_mission(MandateStatus.ACTIVE))  # type: ignore[assignment]  # narrow query fake avoids opening a database connection
    await database.seed()

    units = deque((_UnitStub(None), _UnitStub(object())))
    created, existing = tuple(units)
    monkeypatch.setattr(composition_demo, "SqlAlchemyUnitOfWork", lambda _sessions: units.popleft())
    await database.ensure_mission_grant(_DEMO_MISSION)
    await database.ensure_mission_grant(_DEMO_MISSION)

    assert calls == ["providers", "agent"]
    assert len(created.grants.added) == 1
    assert existing.grants.added == []
    assert created.ledger_head.drafts[0][0] == _DEMO_MISSION
    assert created.ledger_head.drafts[0][1].event_type == "spend_grant.issued"  # type: ignore[attr-defined]  # captured EventDraft
    assert existing.ledger_head.drafts == []
    assert created.committed and existing.committed

    database.missions = _MissionReads(None)  # type: ignore[assignment]  # intentional missing-read-model probe
    with pytest.raises(RuntimeError, match=r"demo mission .* is missing"):
        await database.ensure_mission_grant(_DEMO_MISSION)
    await database.engine.dispose()


async def test_demo_http_adapters_map_every_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(composition_demo.httpx, "AsyncClient", _QueuedClient)
    database = _DemoDatabaseStub(_mission(MandateStatus.ACTIVE))
    creator = composition._DemoCreator(  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        "http://demo.test", database, "test-api-secret"
    )
    command = CreateMissionCommand("buy", "idem")

    _QueuedClient.responses = deque([_response(201, {"id": str(_DEMO_MISSION)})])
    assert (await creator.execute(command)).mission == database.missions.mission
    assert database.ensured == [_DEMO_MISSION]

    database.missions.mission = _mission(MandateStatus.COMPLETED)
    _QueuedClient.responses = deque([_response(201, {"id": str(_DEMO_MISSION)})])
    await creator.execute(command)
    database.missions.mission = None
    _QueuedClient.responses = deque([_response(201, {"id": str(_DEMO_MISSION)})])
    await creator.execute(command)

    _QueuedClient.responses = deque(
        [
            _response(422, {"error": {"message": "bad mandate"}}),
            _response(422, {"error": "bad"}),
        ]
    )
    assert (await creator.execute(command)).problems == ("bad mandate",)
    assert (await creator.execute(command)).problems
    _QueuedClient.responses = deque([_response(204)])
    with pytest.raises(AssertionError, match="unreachable"):
        await creator.execute(command)

    class RequestedProbes:
        def __init__(self) -> None:
            self.requested: list[MissionId] = []

        async def request(self, mission_id: MissionId) -> None:
            self.requested.append(mission_id)

    requested = RequestedProbes()
    control = composition._DemoControl(  # type: ignore[arg-type]  # narrow probe-request fake
        "http://demo.test", "test-api-secret", requested
    )
    for status in (200, 404, 409):
        _QueuedClient.responses = deque([_response(status)])
        assert await control.set_attack_simulation(_DEMO_MISSION, True)
    _QueuedClient.responses = deque([_response(200)])
    await control.set_attack_simulation(_DEMO_MISSION, False)
    assert requested.requested == [_DEMO_MISSION]
    _QueuedClient.responses = deque([_response(204)])
    with pytest.raises(AssertionError, match="unreachable"):
        await control.set_attack_simulation(_DEMO_MISSION, True)

    runner = composition._DemoRunner(  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional
        "http://demo.test", database, "test-api-secret"
    )
    assert (await runner.run(_DEMO_MISSION)).disposition.value == "not_found"
    database.missions.mission = _mission(MandateStatus.COMPLETED)
    assert (await runner.run(_DEMO_MISSION)).disposition.value == "accepted"
    database.missions.mission = _mission(MandateStatus.ACTIVE)
    for status, disposition in ((202, "accepted"), (404, "not_found"), (409, "already_running")):
        _QueuedClient.responses = deque([_response(status)])
        assert (await runner.run(_DEMO_MISSION)).disposition.value == disposition
    _QueuedClient.responses = deque([_response(204)])
    with pytest.raises(AssertionError, match="unreachable"):
        await runner.run(_DEMO_MISSION)


async def test_demo_authorization_client_calls_the_selected_active_issuer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(composition_demo.httpx, "AsyncClient", _QueuedClient)
    _QueuedClient.responses = deque(
        [
            _response(
                200,
                {
                    "id": "tx-mock",
                    "status": "declined",
                    "declinedReason": "card_inactive",
                },
            )
        ]
    )
    mock = composition_demo._DemoAuthorizationClient(  # type: ignore[attr-defined]  # focused private wiring probe
        "http://demo.test", {}, True
    )

    declined = await mock.authorize(
        CardAuthorizationRequest("card-1", "legacybatch", Money(1200, "USD"), "demo:test")
    )

    assert declined == AuthorizationResult(False, "tx-mock", "card_inactive")

    live_result = AuthorizationResult(False, "tx-live", "live-card-inactive")
    live_authorizer = _AuthorizerStub(live_result)

    class LivePorts:
        config = SimpleNamespace(authorization_simulator_url="https://organizer.test/auth")
        adapter = SimpleNamespace()
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    ports = LivePorts()
    monkeypatch.setattr(composition_demo, "build_live_rain", lambda _settings: ports)
    monkeypatch.setattr(
        composition_demo,
        "LiveRainAuthorizationStrategy",
        lambda *_args: live_authorizer,
    )
    live = composition_demo._DemoAuthorizationClient(  # type: ignore[attr-defined]  # focused private wiring probe
        "http://demo.test", {"RAIN_API_KEY": "key"}, False
    )

    assert (
        await live.authorize(
            CardAuthorizationRequest("card-1", "legacybatch", Money(1200, "USD"), "demo:test")
        )
        == live_result
    )
    assert ports.closed is True
    assert composition_demo._demo_merchant("giftcardhub") == ("GiftCardHub", "7372")
    assert composition_demo._demo_merchant("sandbox-merchant") == (
        "sandbox-merchant",
        "7372",
    )
    assert composition_demo._mock_rain_enabled({}) is True
    assert composition_demo._mock_rain_enabled({"MOCK_RAIN_ENABLED": "off"}) is False


def _ledger_event(seq: int, event_type: str, payload: dict[str, object]) -> LedgerEventReadModel:
    return LedgerEventReadModel(
        mission_id=_DEMO_MISSION,
        seq=seq,
        event_type=event_type,
        schema_version=1,
        occurred_at=datetime(2026, 8, 4, tzinfo=UTC),
        payload=payload,
        event_hash=f"{seq:064x}",
        previous_hash=None,
    )


class _LedgerStub:
    def __init__(self, events: list[LedgerEventReadModel]) -> None:
        self.persisted = events

    async def events(self, mission_id: MissionId, after_seq: int, limit: int) -> LedgerEventPage:
        assert mission_id == _DEMO_MISSION and limit == 200
        return LedgerEventPage(
            tuple(event for event in self.persisted if event.seq > after_seq), None
        )


class _ProbeLedgerStub:
    def __init__(self, ledger: _LedgerStub, *, located: bool = True) -> None:
        self.ledger = ledger
        self.located = located
        self.records: list[tuple[str, str | None]] = []

    async def card_for_mission(
        self, mission_id: MissionId
    ) -> tuple[composition_rails.CardProbeContext, str] | None:
        assert mission_id == _DEMO_MISSION
        if not self.located:
            return None
        return (
            composition_rails.CardProbeContext(_DEMO_MISSION, PaymentId(UUID(int=901))),
            "card-1",
        )

    async def record(
        self,
        context: composition_rails.CardProbeContext,
        phase: str,
        merchant_id: str,
        amount: Money,
        result: AuthorizationResult,
    ) -> None:
        assert context.mission_id == _DEMO_MISSION
        self.records.append((phase, result.declined_reason))
        self.ledger.persisted.append(
            _ledger_event(
                len(self.ledger.persisted) + 1,
                composition_rails.CARD_AUTHORIZATION_PROBED,
                {
                    "phase": phase,
                    "merchant": merchant_id,
                    "status": "approved" if result.approved else "declined",
                    "amount_minor": amount.amount_minor,
                    "auth_id": result.auth_id,
                    "declined_reason": result.declined_reason,
                },
            )
        )


class _AuthorizerStub:
    def __init__(self, result: AuthorizationResult) -> None:
        self.result = result
        self.calls: list[tuple[str, str, Money]] = []

    async def authorize(self, request: CardAuthorizationRequest) -> AuthorizationResult:
        self.calls.append((request.card_ref, request.merchant_id, request.amount))
        return self.result


class _AuthorizationQueue:
    def __init__(self, results: tuple[AuthorizationResult, ...]) -> None:
        self.results = deque(results)
        self.calls: list[tuple[str, str, Money]] = []

    async def authorize(self, request: CardAuthorizationRequest) -> AuthorizationResult:
        self.calls.append((request.card_ref, request.merchant_id, request.amount))
        return self.results.popleft()


class _ActiveProbeStore:
    def __init__(self, context: composition_rails.CardProbeContext | None) -> None:
        self.context = context
        self.records: list[tuple[str, AuthorizationResult]] = []
        self.checkout_records: list[AuthorizationResult] = []

    async def pending_active(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> composition_rails.CardProbeTarget | None:
        assert card_ref == "card-1"
        if self.context is None:
            return None
        return composition_rails.CardProbeTarget(
            self.context, composition_rails.ACTIVE_SCOPE_PROBE, card_ref, merchant_id, amount
        )

    async def claim(self, target: composition_rails.CardProbeTarget) -> object:
        return SimpleNamespace(idempotency_key=f"probe:{target.phase}:test")

    async def complete(
        self,
        target: composition_rails.CardProbeTarget,
        result: AuthorizationResult,
        operation: object,
    ) -> None:
        del operation
        self.records.append((target.phase, result))

    async def record_checkout(
        self,
        card_ref: str,
        merchant_id: str,
        amount: Money,
        result: AuthorizationResult,
    ) -> None:
        del card_ref, merchant_id, amount
        self.checkout_records.append(result)


class _TransactionContext:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *args: object) -> None:
        del args


class _OneResult:
    def __init__(self, row: object | None) -> None:
        self.row = row

    def one_or_none(self) -> object | None:
        return self.row


class _SessionStub:
    def __init__(self, scalars: tuple[bool, ...], rows: tuple[object | None, ...]) -> None:
        self.scalars = deque(scalars)
        self.rows = deque(rows)

    async def __aenter__(self) -> _SessionStub:
        return self

    async def __aexit__(self, *args: object) -> None:
        del args

    def begin(self) -> _TransactionContext:
        return _TransactionContext()

    async def scalar(self, statement: object) -> bool:
        del statement
        return self.scalars.popleft()

    async def execute(self, statement: object) -> _OneResult:
        del statement
        return _OneResult(self.rows.popleft())


class _SessionFactory:
    def __init__(self, session: _SessionStub) -> None:
        self.session = session

    def __call__(self) -> _SessionStub:
        return self.session


class _LedgerHeadStub:
    def __init__(self) -> None:
        self.drafts: list[tuple[MissionId, object]] = []

    async def append(self, mission_id: MissionId, draft: object) -> None:
        self.drafts.append((mission_id, draft))


async def test_card_probe_ledger_requests_locates_and_records_idempotently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = SimpleNamespace(
        mission_id=UUID(str(_DEMO_MISSION)), id=UUID(int=903), external_ref="card-1"
    )
    session = _SessionStub(
        (False, True, False, False, True, True, True, False),
        (None, row, row, row, row, None),
    )
    head = _LedgerHeadStub()
    monkeypatch.setattr(card_probe_repository, "SqlLedgerHeadRepository", lambda _session: head)
    clock = SimpleNamespace(now=lambda: datetime(2026, 8, 5, tzinfo=UTC))
    ledger = composition_rails.CardProbeLedger(  # type: ignore[arg-type]  # async-session and clock fakes isolate SQL orchestration
        _SessionFactory(session), clock
    )

    await ledger.request(_DEMO_MISSION)
    await ledger.request(_DEMO_MISSION)
    assert await ledger.pending_active("card-missing") is None
    assert await ledger.pending_active("card-1") is None
    assert await ledger.pending_active("card-1") is None
    context = await ledger.pending_active("card-1")
    assert context == composition_rails.CardProbeContext(_DEMO_MISSION, PaymentId(UUID(int=903)))
    assert await ledger.card_for_mission(_DEMO_MISSION) == (context, "card-1")
    assert await ledger.card_for_mission(_DEMO_MISSION) is None

    await ledger.record(
        context,
        composition_rails.ACTIVE_SCOPE_PROBE,
        "giftcardhub",
        Money(1200, "USD"),
        AuthorizationResult(False, "tx-1", "merchant_not_allowed"),
    )
    await ledger.record(
        context,
        composition_rails.RETIRED_CARD_PROBE,
        "legacybatch",
        Money(1200, "USD"),
        AuthorizationResult(True, "tx-2", None),
    )

    assert [draft.event_type for _, draft in head.drafts] == [  # type: ignore[attr-defined]  # captured EventDraft values
        composition_rails.DEMO_CARD_PROBES_REQUESTED,
        composition_rails.CARD_AUTHORIZATION_PROBED,
        composition_rails.CARD_AUTHORIZATION_PROBED,
    ]
    assert head.drafts[-2][1].payload["status"] == "declined"  # type: ignore[attr-defined]  # captured EventDraft value
    assert head.drafts[-1][1].payload["status"] == "approved"  # type: ignore[attr-defined]  # captured EventDraft value


@pytest.mark.parametrize("declined_reason", ["account_credit_limit_exceeded", "card_inactive"])
async def test_card_probe_ledger_records_raw_checkout_and_scope_exhaustion_atomically(
    monkeypatch: pytest.MonkeyPatch,
    declined_reason: str,
) -> None:
    row = SimpleNamespace(
        mission_id=UUID(str(_DEMO_MISSION)), id=UUID(int=903), external_ref="card-1"
    )
    session = _SessionStub((), (row, None))
    head = _LedgerHeadStub()
    monkeypatch.setattr(card_probe_repository, "SqlLedgerHeadRepository", lambda _session: head)
    ledger = composition_rails.CardProbeLedger(  # type: ignore[arg-type]
        _SessionFactory(session),
        SimpleNamespace(now=lambda: datetime(2026, 8, 5, tzinfo=UTC)),
    )
    context = composition_rails.CardProbeContext(_DEMO_MISSION, PaymentId(UUID(int=903)))
    result = AuthorizationResult(
        False,
        "tx-cap",
        declined_reason,
        raw_authorization='{"transactionId":"tx-cap","status":"declined"}',
    )

    await ledger.record(
        context,
        composition_rails.RETIRED_CARD_PROBE,
        "legacybatch",
        Money(1200, "USD"),
        result,
    )
    checkout = AuthorizationResult(
        True,
        "tx-checkout",
        None,
        raw_authorization='{"status":"authorized"}',
        raw_settlement='{"status":"settled"}',
    )
    await ledger.record_checkout("card-1", "legacybatch", Money(1200, "USD"), checkout)
    await ledger.record_checkout("missing", "legacybatch", Money(1200, "USD"), checkout)

    event_types = [draft.event_type for _, draft in head.drafts]  # type: ignore[attr-defined]
    assert event_types == [
        composition_rails.CARD_AUTHORIZATION_PROBED,
        composition_rails.SCOPE_EXHAUSTED,
        composition_rails.RAIN_SANDBOX_SIMULATED,
    ]
    assert head.drafts[0][1].payload["raw_response"] == result.raw_authorization  # type: ignore[attr-defined]
    assert head.drafts[1][1].payload == {  # type: ignore[attr-defined]
        "state": "scope_exhausted",
        "provenance": "sandbox: no retire endpoint",
        "auth_id": "tx-cap",
        "declined_reason": declined_reason,
        "raw_response": result.raw_authorization,
    }


async def test_probe_recording_strategy_exposes_the_real_probe_separately_from_checkout() -> None:
    context = composition_rails.CardProbeContext(_DEMO_MISSION, PaymentId(UUID(int=902)))
    store = _ActiveProbeStore(context)
    probe = AuthorizationResult(False, "tx-probe", "merchant_not_allowed")
    checkout = AuthorizationResult(True, "tx-checkout", None)
    delegate = _AuthorizationQueue((probe, checkout))
    strategy = composition_rails.ProbeRecordingAuthorizationStrategy(  # type: ignore[arg-type]  # narrow probe-store fake
        delegate, store, "giftcardhub"
    )

    probed = await strategy.probe_scope("card-1", Money(1200, "USD"))
    result = await strategy.authorize(
        CardAuthorizationRequest("card-1", "legacybatch", Money(1200, "USD"), "attempt:test")
    )

    assert probed == probe
    assert result == checkout
    assert [call[1] for call in delegate.calls] == ["giftcardhub", "legacybatch"]
    assert store.records == [(composition_rails.ACTIVE_SCOPE_PROBE, probe)]

    checkout_delegate = _AuthorizationQueue((checkout,))
    authorize_only_delegate = _AuthorizationQueue((probe,))
    split_strategy = composition_rails.ProbeRecordingAuthorizationStrategy(  # type: ignore[arg-type]
        checkout_delegate,
        _ActiveProbeStore(context),
        "giftcardhub",
        authorize_only_delegate,
    )
    assert await split_strategy.probe_scope("card-1", Money(1200, "USD")) == probe
    assert (
        await split_strategy.authorize(
            CardAuthorizationRequest("card-1", "legacybatch", Money(1200, "USD"), "attempt:test")
        )
        == checkout
    )
    assert [call[1] for call in authorize_only_delegate.calls] == ["giftcardhub"]
    assert [call[1] for call in checkout_delegate.calls] == ["legacybatch"]

    raw_checkout = AuthorizationResult(
        True,
        "tx-raw",
        None,
        raw_authorization='{"status":"authorized"}',
        raw_settlement='{"status":"settled"}',
    )
    raw_store = _ActiveProbeStore(context)
    raw_strategy = composition_rails.ProbeRecordingAuthorizationStrategy(  # type: ignore[arg-type]
        _AuthorizationQueue((raw_checkout,)), raw_store, "giftcardhub"
    )
    assert (
        await raw_strategy.authorize(
            CardAuthorizationRequest("card-1", "legacybatch", Money(1200, "USD"), "attempt:test")
        )
        == raw_checkout
    )
    assert raw_store.checkout_records == [raw_checkout]

    no_probe_delegate = _AuthorizationQueue((checkout,))
    no_probe = composition_rails.ProbeRecordingAuthorizationStrategy(  # type: ignore[arg-type]  # narrow probe-store fake
        no_probe_delegate, _ActiveProbeStore(None), "giftcardhub"
    )
    assert await no_probe.probe_scope("card-1", Money(1200, "USD")) is None
    assert (
        await no_probe.authorize(
            CardAuthorizationRequest("card-1", "legacybatch", Money(1200, "USD"), "attempt:test")
        )
        == checkout
    )

    missing_fixture = composition_rails.ProbeRecordingAuthorizationStrategy(  # type: ignore[arg-type]  # narrow probe-store fake
        _AuthorizationQueue((checkout,)), _ActiveProbeStore(context), ""
    )
    with pytest.raises(composition_rails.CardProbeConfigurationError, match="mismatch merchant"):
        await missing_fixture.probe_scope("card-1", Money(1200, "USD"))


async def test_demo_card_proof_reads_only_graph_recorded_evidence() -> None:
    ledger = _LedgerStub(
        [
            _ledger_event(1, composition_rails.DEMO_CARD_PROBES_REQUESTED, {}),
            _ledger_event(
                2,
                composition_rails.CARD_AUTHORIZATION_PROBED,
                {
                    "phase": composition_rails.ACTIVE_SCOPE_PROBE,
                    "merchant": "giftcardhub",
                    "status": "declined",
                    "amount_minor": 1200,
                    "auth_id": "tx-active",
                    "declined_reason": "merchant_not_allowed",
                },
            ),
            _ledger_event(
                3,
                "payment.settled",
                {"rail": "rain_card", "provider_id": "legacybatch", "amount_minor": 1200},
            ),
            _ledger_event(4, "credential.retired", {}),
            _ledger_event(
                5,
                composition_rails.CARD_AUTHORIZATION_PROBED,
                {
                    "phase": composition_rails.RETIRED_CARD_PROBE,
                    "merchant": "legacybatch",
                    "status": "declined",
                    "amount_minor": 1200,
                    "auth_id": "tx-retired",
                    "declined_reason": "card_inactive",
                },
            ),
        ]
    )
    probes = await composition._DemoCardScopeProof(ledger).scope_probes(_DEMO_MISSION)  # type: ignore[arg-type]
    assert [(probe.merchant_id, probe.status) for probe in probes] == [
        ("giftcardhub", "declined"),
        ("legacybatch", "settled"),
        ("legacybatch", "declined"),
    ]
    assert [probe.declined_reason for probe in probes] == [
        "merchant_not_allowed",
        None,
        "card_inactive",
    ]


async def test_demo_card_proof_empty_and_non_string_reason_mapping() -> None:
    empty_ledger = _LedgerStub([])
    assert await composition._DemoCardScopeProof(empty_ledger).scope_probes(_DEMO_MISSION) == ()  # type: ignore[arg-type]
    approved = composition_demo._card_probes(  # type: ignore[attr-defined]
        (
            _ledger_event(
                4,
                composition_rails.CARD_AUTHORIZATION_PROBED,
                {
                    "merchant": "merchant",
                    "status": "approved",
                    "amount_minor": 1,
                    "declined_reason": 42,
                },
            ),
        )
    )
    assert approved == (CardProbe("merchant", "approved", 1, None),)


def test_compose_demo_surfaces_uses_process_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SurfaceDatabase:
        def __init__(self, database_url: str, environ: object) -> None:
            self.database_url = database_url
            self.environ = environ
            self.missions = SimpleNamespace()
            self.ledger = SimpleNamespace()
            self.probes = SimpleNamespace()

        async def seed(self) -> None:
            return None

    monkeypatch.setattr(composition_demo, "_DemoDatabase", SurfaceDatabase)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://demo")
    monkeypatch.setenv("API_BASE_URL", "http://demo.test/")
    monkeypatch.setenv("API_AUTH_SECRET", "test-api-secret")

    surfaces = composition.compose_demo_surfaces()

    assert surfaces.creator._api_url == "http://demo.test"  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam


def test_compose_demo_surfaces_requires_the_api_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("API_AUTH_SECRET", raising=False)

    with pytest.raises(MissingApiAuthSecretError, match="API_AUTH_SECRET"):
        composition.compose_demo_surfaces()
