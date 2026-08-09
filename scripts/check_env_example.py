"""Validate that executable environment inputs are documented in `.env.example`."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Mode = Literal["required-live", "required-local", "optional", "test-only"]


@dataclass(frozen=True, slots=True)
class EnvVariable:
    """One typed environment input and why an operator may need it."""

    name: str
    mode: Mode
    rationale: str


ENVIRONMENT_INVENTORY = (
    EnvVariable("OPENAI_API_KEY", "required-live", "credentialed prompt evals"),
    EnvVariable("OPENAI_MODEL", "required-live", "pinned inference model"),
    EnvVariable("MONAD_RPC_URL", "required-live", "chain reads and receipts"),
    EnvVariable("MONAD_CHAIN_ID", "required-live", "fail-closed network identity"),
    EnvVariable("MONAD_USDC_ADDRESS", "required-live", "wallet balance contract"),
    EnvVariable("X402_FACILITATOR_URL", "required-live", "payment facilitator"),
    EnvVariable("X402_FACILITATOR_MODE", "required-local", "honest demo labeling"),
    EnvVariable("X402_LIVE", "required-local", "mock/live runtime selection"),
    EnvVariable("X402_LIVE_RESOURCE_URL", "required-live", "real settlement smoke target"),
    EnvVariable("X402_BUYER_PRIVATE_KEY", "required-live", "primary payer signing"),
    EnvVariable("X402_SPARE_BUYER_PRIVATE_KEY", "required-live", "backup payer signing"),
    EnvVariable("X402_BUYER_ADDRESS", "required-live", "primary payer canary"),
    EnvVariable("X402_SPARE_BUYER_ADDRESS", "required-live", "backup payer canary"),
    EnvVariable("X402_SELLER_ADDRESS", "required-local", "provider payTo address"),
    EnvVariable("X402_FACILITATOR_SIGNER_PRIVATE_KEY", "optional", "fallback signer"),
    EnvVariable("RAIN_API_BASE_URL", "optional", "sandbox issuing endpoint"),
    EnvVariable("RAIN_API_KEY", "optional", "sandbox authentication"),
    EnvVariable("RAIN_USER_ID", "optional", "sandbox cardholder identity"),
    EnvVariable("RAIN_COMPANY_ID", "optional", "sandbox organization identity"),
    EnvVariable("RAIN_PRODUCT_ID", "optional", "sandbox card product"),
    EnvVariable("RAIN_PRODUCT_REF", "optional", "sandbox card product reference"),
    EnvVariable("RAIN_WEBHOOK_SECRET", "optional", "sandbox webhook authentication"),
    EnvVariable("RAIN_WEBHOOK_SIGNATURE_HEADER", "optional", "webhook signature field"),
    EnvVariable("RAIN_WEBHOOK_TIMESTAMP_HEADER", "optional", "webhook replay field"),
    EnvVariable("RAIN_WEBHOOK_ALGORITHM", "optional", "webhook signature algorithm"),
    EnvVariable("RAIN_WEBHOOK_TOLERANCE_SECONDS", "optional", "webhook replay window"),
    EnvVariable("RAIN_IDEMPOTENCY_HEADER", "optional", "sandbox idempotency field"),
    EnvVariable("RAIN_HTTP_TIMEOUT_SECONDS", "optional", "sandbox request timeout"),
    EnvVariable("RAIN_AUTHORIZATION_SIMULATOR_URL", "optional", "sandbox authorization procedure"),
    EnvVariable("RAIN_CONFORMANCE_ALLOWED_MERCHANT_ID", "optional", "sandbox allowed merchant"),
    EnvVariable("RAIN_CONFORMANCE_MISMATCH_MERCHANT_ID", "optional", "sandbox mismatch merchant"),
    EnvVariable("MOCK_RAIN_ENABLED", "required-local", "mock route gate"),
    EnvVariable("MOCK_RAIN_URL", "required-local", "merchant authorization route"),
    EnvVariable("MOCK_RAIN_WEBHOOK_SECRET", "required-local", "mock webhook HMAC"),
    EnvVariable("LANGFUSE_HOST", "optional", "trace backend"),
    EnvVariable("LANGFUSE_PUBLIC_KEY", "optional", "trace authentication"),
    EnvVariable("LANGFUSE_SECRET_KEY", "optional", "trace authentication"),
    EnvVariable("OTEL_EXPORTER_OTLP_ENDPOINT", "optional", "telemetry export"),
    EnvVariable("OTEL_SERVICE_NAME", "optional", "telemetry service identity"),
    EnvVariable("OTEL_PYTHON_FASTAPI_EXCLUDED_URLS", "optional", "telemetry filtering"),
    EnvVariable("PG_PORT", "required-local", "host Postgres publication"),
    EnvVariable("API_PORT", "required-local", "host API publication"),
    EnvVariable("PROVIDERS_MOCK_PORT", "required-local", "host provider publication"),
    EnvVariable("DATABASE_URL", "required-local", "application database role"),
    EnvVariable("MIGRATOR_DATABASE_URL", "required-local", "DDL owner role"),
    EnvVariable("LANGGRAPH_DATABASE_URL", "required-local", "checkpoint schema owner"),
    EnvVariable("APP_ENCRYPTION_KEY", "required-local", "prepared payload sealing"),
    EnvVariable("API_AUTH_SECRET", "required-local", "local API authentication"),
    EnvVariable("EVENTS_POLL_INTERVAL_MS", "optional", "SSE recovery polling"),
    EnvVariable("PROMPT_ROOT", "optional", "packaged prompt location"),
    EnvVariable("DEMO_AGENT_ID", "optional", "pinned demo agent"),
    EnvVariable("EXACTFLOW_ENDPOINT_URL", "required-local", "paid audition route"),
    EnvVariable("BUDGETFLOW_ENDPOINT_URL", "required-local", "paid audition route"),
    EnvVariable("LEGACYBATCH_ENDPOINT_URL", "required-local", "checkout route"),
    EnvVariable("LEGACYBATCH_TRIAL_ENDPOINT_URL", "required-local", "free trial route"),
    EnvVariable("PROVIDERS_LATENCY_SCALE", "optional", "deterministic mock timing"),
    EnvVariable("PROVIDERS_MOCK_MEMORY", "test-only", "explicit volatile replay opt-in"),
    EnvVariable("PROVIDERS_MOCK_FIXTURES_DIR", "optional", "packaged fixture location"),
    EnvVariable("VITE_API_BASE_URL", "required-local", "browser REST origin"),
    EnvVariable("VITE_SSE_BASE_URL", "required-local", "browser SSE origin"),
    EnvVariable("VITE_MISSION_STREAM_URL", "optional", "legacy explicit SSE URL"),
    EnvVariable("ATTACK_SIMULATION_DEFAULT", "optional", "labeled demo attack default"),
)

_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def parse_example_names(text: str) -> set[str]:
    """Return assignment names, ignoring comments and blank lines."""
    return {
        line.split("=", 1)[0].strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    }


def missing_variables(text: str) -> tuple[EnvVariable, ...]:
    """Return typed inventory rows absent from the supplied example text."""
    present = parse_example_names(text)
    return tuple(variable for variable in ENVIRONMENT_INVENTORY if variable.name not in present)


def main() -> int:
    """Fail CI when an executable input loses its operator documentation."""
    example = (_REPOSITORY_ROOT / ".env.example").read_text(encoding="utf-8")
    missing = missing_variables(example)
    if not missing:
        sys.stdout.write("environment example inventory: ok\n")
        return 0
    rendered = ", ".join(variable.name for variable in missing)
    sys.stderr.write(f".env.example missing typed environment inputs: {rendered}\n")
    return 1


if __name__ == "__main__":  # pragma: no cover - CI invokes the entrypoint
    raise SystemExit(main())
