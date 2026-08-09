"""Rain and x402 adapter assembly plus the registered strategy catalog."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Protocol, cast
from urllib.parse import urlparse

import httpx
from eth_account import Account
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.payment.probe_card_authorization import (
    CardProbeConfigurationError,
    ProbeCardAuthorization,
)
from procuregraph.application.payment.rail_strategies import (
    RainCardPreparation,
    RainCardRailStrategy,
    X402RailStrategy,
)
from procuregraph.application.ports.card_authorization import (
    CardAuthorizationPort,
)
from procuregraph.application.ports.card_issuance import CardIssuancePort
from procuregraph.application.ports.card_lifecycle import CardLifecyclePort
from procuregraph.application.ports.card_probe_repository import (
    ACTIVE_SCOPE_PROBE,
    RETIRED_CARD_PROBE,
    CardProbeContext,
    CardProbeInProgressError,
    CardProbeTarget,
)
from procuregraph.application.ports.card_rollback import CardRollbackPort
from procuregraph.application.ports.card_transactions_query import CardTransactionsQueryPort
from procuregraph.application.ports.payment_rails import PaymentRailCatalog
from procuregraph.application.ports.rain_webhook_verifier import RainWebhookVerifierPort
from procuregraph.composition.settings import MissingLiveCredentialError, Settings
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.id_generator import IdGenerator
from procuregraph.infrastructure.db.card_probe_repository import (
    CARD_AUTHORIZATION_PROBED,
    DEMO_CARD_PROBES_REQUESTED,
    RAIN_SANDBOX_SIMULATED,
    SCOPE_EXHAUSTED,
    SqlCardProbeRepository,
)
from procuregraph.infrastructure.rails.provider_checkout import HttpProviderCheckout
from procuregraph.infrastructure.rails.provider_fulfillment import HttpProviderFulfillment
from procuregraph.infrastructure.rails.rain.card_adapter import RainCardAdapter
from procuregraph.infrastructure.rails.rain.live.authorization import (
    LiveRainAuthorizationStrategy,
)
from procuregraph.infrastructure.rails.rain.live.config import RainLiveConfig
from procuregraph.infrastructure.rails.rain.live.factory import LiveRainPorts, build_live_rain
from procuregraph.infrastructure.rails.rain.live.simulator import (
    LiveRainSandboxAuthorizationStrategy,
    LiveRainSandboxProbeAuthorizationStrategy,
)
from procuregraph.infrastructure.rails.rain.merchant_adapter import (
    MerchantProfile,
    MockMerchantAuthAdapter,
)
from procuregraph.infrastructure.rails.rain.merchant_http_adapter import MockMerchantHttpAdapter
from procuregraph.infrastructure.rails.rain.mock_issuer import MockRainCardIssuer
from procuregraph.infrastructure.rails.rain.store import MockRainStore
from procuregraph.infrastructure.rails.rain.webhook import MockRainWebhook
from procuregraph.infrastructure.rails.rain.webhook_adapter import RainWebhookVerifierAdapter
from procuregraph.infrastructure.rails.x402.client import FacilitatorClient
from procuregraph.infrastructure.rails.x402.payment import X402PaymentEngine
from procuregraph.infrastructure.rails.x402.port_binding import X402RailAdapter
from procuregraph.infrastructure.rails.x402.prepared_store import SessionScopedPreparedPayloadStore
from procuregraph.infrastructure.rails.x402.receipt import ReceiptVerifier
from procuregraph.infrastructure.rails.x402.signer import ExactPayloadSigner
from procuregraph.infrastructure.rails.x402.status import X402StatusEngine
from procuregraph.infrastructure.seeds.catalog import OFFER_FACTS

MONAD_RPC_URL: Final = "https://testnet-rpc.monad.xyz"
MOCK_BUYER_KEY: Final = "0x" + "11" * 32

__all__ = [
    "ACTIVE_SCOPE_PROBE",
    "CARD_AUTHORIZATION_PROBED",
    "DEMO_CARD_PROBES_REQUESTED",
    "RAIN_SANDBOX_SIMULATED",
    "RETIRED_CARD_PROBE",
    "SCOPE_EXHAUSTED",
    "CardProbeConfigurationError",
    "CardProbeContext",
    "CardProbeInProgressError",
    "CardProbeLedger",
    "CardProbeTarget",
    "ProbeRecordingAuthorizationStrategy",
    "RailBundle",
    "build_rails",
]


class CardRail(CardIssuancePort, CardLifecyclePort, CardTransactionsQueryPort, Protocol):
    pass


CardProbeLedger = SqlCardProbeRepository
ProbeRecordingAuthorizationStrategy = ProbeCardAuthorization


@dataclass(frozen=True)
class RailBundle:
    catalog: PaymentRailCatalog
    x402: X402RailAdapter
    card: CardRail
    rain_store: MockRainStore
    merchant_http: MockMerchantHttpAdapter
    live_rain: LiveRainPorts | None
    rain_verifier: RainWebhookVerifierPort
    compensation_card: CardLifecyclePort
    card_rollback: CardRollbackPort
    card_probes: ProbeCardAuthorization


def build_rails(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    ids: IdGenerator,
    clock: Clock,
) -> RailBundle:
    rain_store = MockRainStore()
    webhook = MockRainWebhook(_webhook_secret(settings), clock, ids)
    issuer = MockRainCardIssuer(rain_store, webhook, ids, clock)
    merchant_http = MockMerchantHttpAdapter(issuer)
    profiles = _merchant_profiles()
    scoped_sandbox = _live_rain_sandbox(settings)
    authorization_url = (
        None
        if settings.mock_rain_enabled or scoped_sandbox
        else _confirmed_live_authorization_url(settings)
    )
    live_rain = (
        None
        if settings.mock_rain_enabled
        else build_live_rain(settings, merchants=profiles, sessions=sessions)
    )
    card: CardRail = RainCardAdapter(issuer, clock) if live_rain is None else live_rain.adapter
    verifier: RainWebhookVerifierPort = (
        RainWebhookVerifierAdapter(webhook) if live_rain is None else live_rain.webhook_verifier
    )
    authorizer: CardAuthorizationPort = (
        MockMerchantAuthAdapter(issuer, profiles)
        if live_rain is None
        else (
            LiveRainSandboxAuthorizationStrategy(live_rain.simulator, profiles)
            if scoped_sandbox
            else LiveRainAuthorizationStrategy(authorization_url or "", http, live_rain.adapter)
        )
    )
    merchant = ProbeRecordingAuthorizationStrategy(
        authorizer,
        CardProbeLedger(sessions, clock),
        (
            "giftcardhub"
            if live_rain is None or scoped_sandbox
            else live_rain.config.conformance_mismatch_merchant_id
        ),
        (
            LiveRainSandboxProbeAuthorizationStrategy(live_rain.simulator, profiles)
            if live_rain is not None and scoped_sandbox
            else None
        ),
    )
    x402 = _x402_adapter(settings, sessions, http, ids)
    catalog = PaymentRailCatalog(
        (
            RainCardRailStrategy(
                merchant,
                card,
                RainCardPreparation(card),
                checkout=(
                    HttpProviderCheckout(http)
                    if settings.llm_is_live and not scoped_sandbox
                    else None
                ),
                scope_probe=merchant,
                fulfillment=(HttpProviderFulfillment(http) if scoped_sandbox else None),
                strict_transaction_identity=scoped_sandbox,
            ),
            X402RailStrategy(x402, x402),
        )
    )
    compensation_card = card
    card_rollback = (
        live_rain.card_rollback if live_rain is not None else cast(CardRollbackPort, card)
    )
    return RailBundle(
        catalog,
        x402,
        card,
        rain_store,
        merchant_http,
        live_rain,
        verifier,
        compensation_card,
        card_rollback,
        merchant,
    )


def _x402_adapter(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    ids: IdGenerator,
) -> X402RailAdapter:
    store = SessionScopedPreparedPayloadStore(sessions, settings.payload_secret)
    signer = ExactPayloadSigner(Account.from_key(_buyer_key(settings)))
    payment = X402PaymentEngine(http, signer, store, ids)
    status = X402StatusEngine(
        store,
        ReceiptVerifier(http, settings.environ.get("MONAD_RPC_URL", MONAD_RPC_URL)),
        FacilitatorClient(http, settings.x402_facilitator_url),
    )
    return X402RailAdapter(payment, status)


def _buyer_key(settings: Settings) -> str:
    configured = settings.environ.get("X402_BUYER_PRIVATE_KEY", "")
    if configured:
        return configured
    if settings.x402_live:
        raise MissingLiveCredentialError(
            "X402_LIVE=1 requires X402_BUYER_PRIVATE_KEY; refusing to sign testnet "
            "payments with the throwaway MOCK key"
        )
    return MOCK_BUYER_KEY


def _merchant_profiles() -> Mapping[str, MerchantProfile]:
    profiles = {
        fact.merchant_id: MerchantProfile(name=fact.merchant_name, mcc="7372")
        for fact in OFFER_FACTS
    }
    profiles["giftcardhub"] = MerchantProfile(name="GiftCardHub", mcc="5947")
    return profiles


def _webhook_secret(settings: Settings) -> str:
    return settings.environ.get("MOCK_RAIN_WEBHOOK_SECRET", "procuregraph-mock-webhook")


def _confirmed_live_authorization_url(settings: Settings) -> str:
    # Preserve the credential-inventory error order before the checkout-specific gate.
    config = RainLiveConfig.from_mapping(settings.environ, live_mode=True)
    authorization_url = config.authorization_simulator_url
    parsed = urlparse(authorization_url)
    if authorization_url and parsed.scheme in {"http", "https"} and parsed.netloc:
        return authorization_url
    raise MissingLiveCredentialError(
        "Rain LIVE checkout route is unconfirmed. Unresolved organizer question: "
        "which sandbox authorization procedure and URL should initiate a card charge? "
        "Set RAIN_AUTHORIZATION_SIMULATOR_URL only after confirmation; refusing to "
        "route a live card into the mock issuer."
    )


def _live_rain_sandbox(settings: Settings) -> bool:
    return settings.environ.get("LIVE_RAIN_SANDBOX", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
