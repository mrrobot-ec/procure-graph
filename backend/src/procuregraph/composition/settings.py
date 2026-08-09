"""Process-boundary settings and live-rung credential validation."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final
from uuid import UUID

from procuregraph.domain.shared.ids import AgentId
from procuregraph.infrastructure.events.config import EventStreamConfig, listen_dsn
from procuregraph.infrastructure.telemetry import TelemetryConfig

DEFAULT_DATABASE_URL: Final = "postgresql+psycopg://app_rw:app_rw@localhost:5432/procuregraph"
DEFAULT_DEMO_DATABASE_URL: Final = "postgresql+psycopg://app_rw:app_rw@localhost:15432/procuregraph"
# The shipped path uses nginx to inject the operator bearer; the API port is compose-private.
DEFAULT_DEMO_API_URL: Final = "http://localhost:4173/api"
DEFAULT_MODEL: Final = "gpt-4o-mini"
LIVE_FACILITATOR_URL: Final = "https://x402-facilitator.molandak.org"
MOCK_FACILITATOR_PATH: Final = "/mock-facilitator"
DEMO_AGENT_ID: Final = UUID("00000000-0000-0000-0000-00000000d310")
BACKEND_ROOT: Final = Path(__file__).resolve().parents[3]
_TRUE_FLAGS: Final = frozenset({"1", "true", "yes", "on"})
_FALSE_FLAGS: Final = frozenset({"0", "false", "no", "off"})


class MissingLiveCredentialError(RuntimeError):
    """Raised when a live rung lacks the credential it requires."""


class MissingApiAuthSecretError(RuntimeError):
    """Raised when public mutation authentication has no secret."""


def _flag(environ: Mapping[str, str], name: str, *, default: bool = False) -> bool:
    raw = environ.get(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in _TRUE_FLAGS:
        return True
    if normalized in _FALSE_FLAGS:
        return False
    raise ValueError(f"{name} must be a boolean (true/false, yes/no, on/off, or 1/0)")


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str
    langgraph_database_url: str
    telemetry: TelemetryConfig
    events: EventStreamConfig
    prompt_root: Path
    mock_rain_enabled: bool
    x402_live: bool
    x402_facilitator_url: str
    openai_api_key: str
    openai_model: str
    payload_secret: bytes
    api_auth_secret: str
    demo_agent_id: AgentId
    environ: Mapping[str, str] = field(default_factory=dict)

    @property
    def llm_is_live(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def rain_is_scoped_sandbox(self) -> bool:
        return _flag(self.environ, "LIVE_RAIN_SANDBOX")

    @property
    def rung(self) -> Mapping[str, str]:
        return {
            "x402": "live" if self.x402_live else "mock",
            "rain": "mock" if self.mock_rain_enabled else "live",
            "llm": "openai" if self.llm_is_live else "fixture",
        }

    @property
    def schema_root(self) -> Path:
        return self.prompt_root / "boilerplate"

    @classmethod
    def from_mapping(cls, environ: Mapping[str, str]) -> Settings:
        database_url = environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)
        x402_live = _flag(environ, "X402_LIVE")
        live_rain_sandbox = _flag(environ, "LIVE_RAIN_SANDBOX")
        mock_rain_enabled = (
            False if live_rain_sandbox else _flag(environ, "MOCK_RAIN_ENABLED", default=True)
        )
        openai_api_key = environ.get("OPENAI_API_KEY", "")
        api_auth_secret = environ.get("API_AUTH_SECRET", "").strip()
        if not api_auth_secret:
            raise MissingApiAuthSecretError(
                "API_AUTH_SECRET is required; refusing to expose unauthenticated mutations"
            )
        payload_secret = environ.get("APP_ENCRYPTION_KEY", "procuregraph-local")
        if (x402_live or not mock_rain_enabled or bool(openai_api_key)) and payload_secret in {
            "",
            "procuregraph-local",
        }:
            raise MissingLiveCredentialError(
                "APP_ENCRYPTION_KEY must be non-default when any live subsystem rung is enabled"
            )
        return cls(
            database_url=database_url,
            langgraph_database_url=environ.get("LANGGRAPH_DATABASE_URL", listen_dsn(database_url)),
            telemetry=TelemetryConfig.from_mapping(environ),
            events=EventStreamConfig.from_mapping(environ),
            prompt_root=Path(environ.get("PROMPT_ROOT", str(BACKEND_ROOT / "prompts"))),
            mock_rain_enabled=mock_rain_enabled,
            x402_live=x402_live,
            x402_facilitator_url=environ.get(
                "X402_FACILITATOR_URL",
                LIVE_FACILITATOR_URL if x402_live else MOCK_FACILITATOR_PATH,
            ),
            openai_api_key=openai_api_key,
            openai_model=environ.get("OPENAI_MODEL", DEFAULT_MODEL),
            payload_secret=payload_secret.encode(),
            api_auth_secret=api_auth_secret,
            demo_agent_id=AgentId(UUID(environ.get("DEMO_AGENT_ID", str(DEMO_AGENT_ID)))),
            environ=dict(environ),
        )

    @classmethod
    def from_env(cls) -> Settings:
        return cls.from_mapping(os.environ)
