"""Idempotent demo bootstrap: providers, scoring policy reference, DEMO-FIXTURE agent."""

from procuregraph.infrastructure.seeds.catalog import (
    OFFER_FACTS,
    PROVIDERS,
    SCORING_POLICY_CONFIG,
    OfferFact,
    ProviderSeed,
    scoring_policy,
)
from procuregraph.infrastructure.seeds.clock import SystemClock
from procuregraph.infrastructure.seeds.demo_agent import (
    DEMO_AGENT_ID,
    DEMO_PROMPT_VERSION_ID,
    DemoAgentFixture,
    DemoAgentSeedResult,
    FixtureSectionsGenerator,
    load_demo_agent_fixture,
    seed_demo_agent,
    tier1_fixture_report,
)
from procuregraph.infrastructure.seeds.errors import DemoAgentFixtureError, SeedError
from procuregraph.infrastructure.seeds.fixed_id import FixedId
from procuregraph.infrastructure.seeds.hidden_sets import (
    FileHiddenSets,
    HiddenSet,
    InvalidHiddenSetError,
    load_hidden_set,
)
from procuregraph.infrastructure.seeds.null_publisher import NullEventPublisher
from procuregraph.infrastructure.seeds.providers import (
    ProviderSeedReport,
    provider_rows,
    seed_providers,
)

__all__ = [
    "DEMO_AGENT_ID",
    "DEMO_PROMPT_VERSION_ID",
    "OFFER_FACTS",
    "PROVIDERS",
    "SCORING_POLICY_CONFIG",
    "DemoAgentFixture",
    "DemoAgentFixtureError",
    "DemoAgentSeedResult",
    "FileHiddenSets",
    "FixedId",
    "FixtureSectionsGenerator",
    "HiddenSet",
    "InvalidHiddenSetError",
    "NullEventPublisher",
    "OfferFact",
    "ProviderSeed",
    "ProviderSeedReport",
    "SeedError",
    "SystemClock",
    "load_demo_agent_fixture",
    "load_hidden_set",
    "provider_rows",
    "scoring_policy",
    "seed_demo_agent",
    "seed_providers",
    "tier1_fixture_report",
]
