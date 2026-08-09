"""Environment-driven configuration for the mock provider app."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_FACILITATOR_URL = "https://x402-facilitator.molandak.org"
DEFAULT_MOCK_RAIN_URL = "http://localhost:8000/mock-rain/authorize"


class MissingConfigurationError(ValueError):
    """A required environment variable is absent."""


@dataclass(frozen=True)
class Settings:
    """Runtime configuration with an explicit durable-or-test replay backend.

    latency_scale multiplies the nominal simulated provider latency — 1.0 for
    demo realism, 0.0 in unit tests.
    """

    facilitator_url: str
    seller_address: str
    mock_rain_url: str
    latency_scale: float
    database_url: str | None
    memory_replay_store: bool

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        """Build settings from an environment mapping (injected for testability)."""
        seller_address = env.get("X402_SELLER_ADDRESS")
        if not seller_address:
            raise MissingConfigurationError(
                "X402_SELLER_ADDRESS is required (payTo wallet for x402 offers)"
            )
        database_url = env.get("DATABASE_URL") or None
        memory_replay_store = env.get("PROVIDERS_MOCK_MEMORY") == "1"
        if database_url is None and not memory_replay_store:
            raise MissingConfigurationError(
                "DATABASE_URL is required unless PROVIDERS_MOCK_MEMORY=1 explicitly enables "
                "the test-only in-memory replay store"
            )
        return cls(
            facilitator_url=env.get("X402_FACILITATOR_URL", DEFAULT_FACILITATOR_URL),
            seller_address=seller_address,
            mock_rain_url=env.get("MOCK_RAIN_URL", DEFAULT_MOCK_RAIN_URL),
            latency_scale=float(env.get("PROVIDERS_LATENCY_SCALE", "1.0")),
            database_url=database_url,
            memory_replay_store=memory_replay_store,
        )
