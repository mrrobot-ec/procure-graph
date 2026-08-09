"""Deployed API/database surfaces used by the narrated demo CLI."""

import asyncio
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from procuregraph.application.ports.card_authorization import (
    CardAuthorizationRequest,
    CardAuthorizationResult,
)
from procuregraph.application.ports.ledger_queries import LedgerEventReadModel
from procuregraph.application.ports.mission_control import (
    MissionControlDisposition,
    MissionControlResult,
)
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.application.ports.mission_runner import MissionRunDisposition, MissionRunResult
from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.application.procurement.create_mission import (
    CreateMissionCommand,
    CreateMissionDisposition,
    CreateMissionResult,
)
from procuregraph.composition.rails import (
    CARD_AUTHORIZATION_PROBED,
    CardProbeLedger,
)
from procuregraph.composition.settings import (
    BACKEND_ROOT,
    DEFAULT_DEMO_API_URL,
    DEFAULT_DEMO_DATABASE_URL,
    DEMO_AGENT_ID,
    MissingApiAuthSecretError,
    _flag,
)
from procuregraph.domain.agents.grant import SpendGrant
from procuregraph.domain.agents.status import AgentStatus
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import AgentId, GrantId, MissionId
from procuregraph.domain.shared.money import USD, Money
from procuregraph.infrastructure.db.queries.ledger_queries import SqlLedgerQueries
from procuregraph.infrastructure.db.queries.mission_queries import SqlMissionQueries
from procuregraph.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from procuregraph.infrastructure.rails.rain.live.authorization import (
    LiveRainAuthorizationStrategy,
)
from procuregraph.infrastructure.rails.rain.live.factory import build_live_rain
from procuregraph.infrastructure.rails.rain.live.simulator import (
    LiveRainSandboxProbeAuthorizationStrategy,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import MerchantProfile
from procuregraph.infrastructure.seeds.clock import SystemClock
from procuregraph.infrastructure.seeds.demo_agent import load_demo_agent_fixture, seed_demo_agent
from procuregraph.infrastructure.seeds.null_publisher import NullEventPublisher
from procuregraph.infrastructure.seeds.providers import seed_providers
from procuregraph.interfaces.cli.demo import CardProbe, DemoSurfaces


class DemoMissionGrantInitializer:
    """Establish the demo agent's starting authority for one demo mission.

    Provisions the labeled local operator grant and clears any freeze left over
    from a previous mission's attack, so every demo mission — CLI or browser —
    starts from the same clean, active baseline.
    """

    def __init__(self, uow: UnitOfWorkFactory, agent_id: AgentId, clock: Clock) -> None:
        self._uow = uow
        self._agent_id = agent_id
        self._clock = clock

    async def initialize(self, mission: MissionReadModel) -> None:
        async with self._uow() as unit:
            # A prior demo mission's attack freezes the demo agent GLOBALLY: the
            # freeze lands on the single agent row, and only the grant revocation
            # is mission-scoped. `make demo` reseeds (and thereby reactivates)
            # the agent every run, but the browser/API path never reseeds — so
            # without this, the SECOND live mission blocks its own legitimate
            # purchase on agent_authority_inactive. Clearing a stale freeze here
            # gives every demo mission the same clean start the CLI reseed gives.
            agent = await unit.agents.get_for_update(self._agent_id)
            if agent.status is AgentStatus.FROZEN:
                agent.reactivate()
            existing = await unit.grants.mission_grant_for_update(self._agent_id, mission.id)
            if existing is None:
                ceiling = Money(mission.total_budget_minor, USD)
                grant_id = GrantId(
                    uuid5(
                        NAMESPACE_URL,
                        f"procuregraph-demo-grant:{mission.id}",
                    )
                )
                await unit.grants.add(
                    SpendGrant(
                        id=grant_id,
                        agent_id=self._agent_id,
                        mission_id=mission.id,
                        max_per_task=ceiling,
                        max_total=ceiling,
                        granted_by="demo-operator",
                    )
                )
                await unit.ledger_head.append(
                    mission.id,
                    EventDraft(
                        event_type="spend_grant.issued",
                        occurred_at=self._clock.now(),
                        payload={
                            "agent_id": str(self._agent_id),
                            "grant_id": str(grant_id),
                            "max_per_task_minor": ceiling.amount_minor,
                            "max_total_minor": ceiling.amount_minor,
                            "state": "active",
                        },
                    ),
                )
            await unit.commit()


class _DemoDatabase:
    def __init__(self, database_url: str, environ: Mapping[str, str]) -> None:
        self.engine = create_async_engine(database_url)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.missions = SqlMissionQueries(self.sessions)
        self.ledger = SqlLedgerQueries(self.sessions)
        self.probes = CardProbeLedger(self.sessions, SystemClock())
        self._grant_initializer = DemoMissionGrantInitializer(
            lambda: SqlAlchemyUnitOfWork(self.sessions), AgentId(DEMO_AGENT_ID), SystemClock()
        )
        self._environ = {
            **environ,
            "EXACTFLOW_ENDPOINT_URL": environ.get(
                "EXACTFLOW_ENDPOINT_URL", "http://localhost:8001/providers/exactflow/audition"
            ),
            "BUDGETFLOW_ENDPOINT_URL": environ.get(
                "BUDGETFLOW_ENDPOINT_URL", "http://localhost:8001/providers/budgetflow/audition"
            ),
            "LEGACYBATCH_ENDPOINT_URL": environ.get(
                "LEGACYBATCH_ENDPOINT_URL", "http://localhost:8001/providers/legacybatch/checkout"
            ),
            "LEGACYBATCH_TRIAL_ENDPOINT_URL": environ.get(
                "LEGACYBATCH_TRIAL_ENDPOINT_URL",
                "http://localhost:8001/providers/legacybatch/trial",
            ),
        }

    async def seed(self) -> None:
        await seed_providers(self.engine, self._environ)
        await seed_demo_agent(
            uow=lambda: SqlAlchemyUnitOfWork(self.sessions),
            clock=SystemClock(),
            publisher=NullEventPublisher(),
            fixture=load_demo_agent_fixture(BACKEND_ROOT.parent / "evals" / "demo_agent"),
        )

    async def ensure_mission_grant(self, mission_id: MissionId) -> None:
        mission = await self.missions.get(mission_id)
        if mission is None:
            raise RuntimeError(f"demo mission {mission_id} is missing")
        await self._grant_initializer.initialize(mission)


class _DemoCreator:
    def __init__(self, api_url: str, database: _DemoDatabase, api_auth_secret: str) -> None:
        self._api_url = api_url
        self._database = database
        self._api_auth_secret = api_auth_secret

    async def execute(self, command: CreateMissionCommand) -> CreateMissionResult:
        async with httpx.AsyncClient(base_url=self._api_url, timeout=30.0) as client:
            response = await client.post(
                "/missions",
                json={"nl_request": command.nl_request},
                headers={
                    "Authorization": f"Bearer {self._api_auth_secret}",
                    "Idempotency-Key": command.idempotency_key,
                },
            )
        if response.status_code == httpx.codes.CREATED:
            raw = cast("Mapping[str, object]", response.json())
            mission_id = MissionId(UUID(str(raw["id"])))
            mission = await self._database.missions.get(mission_id)
            if mission is not None and mission.status is not MandateStatus.COMPLETED:
                await self._database.ensure_mission_grant(mission_id)
            return CreateMissionResult(CreateMissionDisposition.REPLAYED, mission)
        if response.status_code == httpx.codes.UNPROCESSABLE_ENTITY:
            raw = cast("Mapping[str, object]", response.json())
            error = raw.get("error")
            message = error.get("message") if isinstance(error, Mapping) else response.text
            return CreateMissionResult(CreateMissionDisposition.INVALID, problems=(str(message),))
        response.raise_for_status()
        raise AssertionError("unreachable")


class _DemoControl:
    def __init__(
        self,
        api_url: str,
        api_auth_secret: str,
        probes: CardProbeLedger | None = None,
    ) -> None:
        self._api_url = api_url
        self._api_auth_secret = api_auth_secret
        self._probes = probes

    async def set_attack_simulation(
        self, mission_id: MissionId, enabled: bool
    ) -> MissionControlResult:
        async with httpx.AsyncClient(base_url=self._api_url, timeout=30.0) as client:
            response = await client.post(
                f"/missions/{mission_id}/attack-simulation",
                json={"enabled": enabled},
                headers={"Authorization": f"Bearer {self._api_auth_secret}"},
            )
        dispositions = {
            200: MissionControlDisposition.ACCEPTED,
            404: MissionControlDisposition.NOT_FOUND,
            409: MissionControlDisposition.CONFLICT,
        }
        if response.status_code in dispositions:
            disposition = dispositions[response.status_code]
            if (
                enabled
                and disposition is MissionControlDisposition.ACCEPTED
                and self._probes is not None
            ):
                await self._probes.request(mission_id)
            return MissionControlResult(disposition)
        response.raise_for_status()
        raise AssertionError("unreachable")


class _DemoRunner:
    def __init__(self, api_url: str, database: _DemoDatabase, api_auth_secret: str) -> None:
        self._api_url = api_url
        self._database = database
        self._api_auth_secret = api_auth_secret

    async def run(self, mission_id: MissionId) -> MissionRunResult:
        mission = await self._database.missions.get(mission_id)
        if mission is None:
            return MissionRunResult(MissionRunDisposition.NOT_FOUND)
        if mission.status is MandateStatus.COMPLETED:
            return MissionRunResult(MissionRunDisposition.ACCEPTED, mission)
        async with httpx.AsyncClient(base_url=self._api_url, timeout=30.0) as client:
            response = await client.post(
                f"/missions/{mission_id}/run",
                headers={"Authorization": f"Bearer {self._api_auth_secret}"},
            )
        dispositions = {
            202: MissionRunDisposition.ACCEPTED,
            404: MissionRunDisposition.NOT_FOUND,
            409: MissionRunDisposition.ALREADY_RUNNING,
        }
        if response.status_code in dispositions:
            return MissionRunResult(dispositions[response.status_code], mission)
        response.raise_for_status()
        raise AssertionError("unreachable")


@dataclass(frozen=True, slots=True)
class _DemoLiveRainSettings:
    environ: Mapping[str, str]
    mock_rain_enabled: bool = False
    payload_secret: bytes = b"demo-read-only-adapter"


class _DemoAuthorizationClient:
    """Call the issuer process that owns the card; never reconstruct its decision."""

    def __init__(self, api_url: str, environ: Mapping[str, str], mock_rain_enabled: bool) -> None:
        self._api_url = api_url
        self._environ = dict(environ)
        self._mock_rain_enabled = mock_rain_enabled

    async def authorize(self, request: CardAuthorizationRequest) -> CardAuthorizationResult:
        card_ref = request.card_ref
        merchant_id = request.merchant_id
        amount = request.amount
        if self._mock_rain_enabled:
            return await self._mock_authorization(card_ref, merchant_id, amount)
        merchants = _demo_merchants()
        scoped_sandbox = _flag(self._environ, "LIVE_RAIN_SANDBOX")
        ports = (
            build_live_rain(_DemoLiveRainSettings(self._environ), merchants=merchants)
            if scoped_sandbox
            else build_live_rain(_DemoLiveRainSettings(self._environ))
        )
        try:
            if scoped_sandbox:
                return await LiveRainSandboxProbeAuthorizationStrategy(
                    ports.simulator, merchants
                ).authorize(request)
            async with httpx.AsyncClient(timeout=30.0) as client:
                strategy = LiveRainAuthorizationStrategy(
                    ports.config.authorization_simulator_url,
                    client,
                    ports.adapter,
                )
                return await strategy.authorize(request)
        finally:
            await ports.aclose()

    async def _mock_authorization(
        self, card_ref: str, merchant_id: str, amount: Money
    ) -> CardAuthorizationResult:
        profile = _demo_merchant(merchant_id)
        async with httpx.AsyncClient(base_url=self._api_url, timeout=30.0) as client:
            response = await client.post(
                "/mock-rain/authorize",
                json={
                    "card_id": card_ref,
                    "merchant_id": merchant_id,
                    "merchant_name": profile[0],
                    "mcc": profile[1],
                    "amount_cents": amount.amount_minor,
                },
            )
            response.raise_for_status()
            raw = cast("Mapping[str, object]", response.json())
        status = str(raw.get("status"))
        auth_id = raw.get("id")
        declined_reason = raw.get("declinedReason")
        return CardAuthorizationResult(
            approved=status in {"pending", "completed"},
            auth_id=str(auth_id) if isinstance(auth_id, str) else None,
            declined_reason=(str(declined_reason) if isinstance(declined_reason, str) else None),
        )


class _DemoCardScopeProof:
    def __init__(self, ledger: SqlLedgerQueries) -> None:
        self._ledger = ledger

    async def scope_probes(self, mission_id: MissionId) -> tuple[CardProbe, ...]:
        return _card_probes(await self._events(mission_id))

    async def _events(self, mission_id: MissionId) -> tuple[LedgerEventReadModel, ...]:
        events: list[LedgerEventReadModel] = []
        cursor = 0
        while True:
            page = await self._ledger.events(mission_id, after_seq=cursor, limit=200)
            events.extend(page.events)
            if page.next_seq is None:
                break
            cursor = page.next_seq
        return tuple(events)


def _card_probes(events: tuple[LedgerEventReadModel, ...]) -> tuple[CardProbe, ...]:
    probes: list[CardProbe] = []
    for event in events:
        if event.event_type == CARD_AUTHORIZATION_PROBED:
            probes.append(
                CardProbe(
                    merchant_id=str(event.payload.get("merchant")),
                    status=str(event.payload.get("status")),
                    amount_minor=int(cast(int, event.payload.get("amount_minor"))),
                    declined_reason=(
                        str(event.payload["declined_reason"])
                        if isinstance(event.payload.get("declined_reason"), str)
                        else None
                    ),
                )
            )
        elif event.event_type == "payment.settled" and event.payload.get("rail") == "rain_card":
            probes.append(
                CardProbe(
                    str(event.payload.get("provider_id")),
                    "settled",
                    int(cast(int, event.payload.get("amount_minor"))),
                )
            )
    return tuple(probes)


def _demo_merchant(merchant_id: str) -> tuple[str, str]:
    names = {
        "legacybatch": "LegacyBatch",
        "giftcardhub": "GiftCardHub",
    }
    return names.get(merchant_id, merchant_id), "7372"


def _demo_merchants() -> dict[str, MerchantProfile]:
    return {
        "legacybatch": MerchantProfile("LegacyBatch", "7372"),
        "giftcardhub": MerchantProfile("GiftCardHub", "5947"),
    }


def _mock_rain_enabled(environ: Mapping[str, str]) -> bool:
    if _flag(environ, "LIVE_RAIN_SANDBOX"):
        return False
    return _flag(environ, "MOCK_RAIN_ENABLED", default=True)


def compose_demo_surfaces() -> DemoSurfaces:
    environ = dict(os.environ)
    database = _DemoDatabase(environ.get("DATABASE_URL", DEFAULT_DEMO_DATABASE_URL), environ)
    api_url = environ.get("API_BASE_URL", DEFAULT_DEMO_API_URL).rstrip("/")
    api_auth_secret = environ.get("API_AUTH_SECRET", "")
    if not api_auth_secret:
        raise MissingApiAuthSecretError("API_AUTH_SECRET is required by the demo API client")
    return DemoSurfaces(
        seed=database.seed,
        creator=_DemoCreator(api_url, database, api_auth_secret),
        control=_DemoControl(api_url, api_auth_secret, database.probes),
        runner=_DemoRunner(api_url, database, api_auth_secret),
        missions=database.missions,
        ledger=database.ledger,
        scope=_DemoCardScopeProof(database.ledger),
        clock=SystemClock(),
        sleep=asyncio.sleep,
    )
