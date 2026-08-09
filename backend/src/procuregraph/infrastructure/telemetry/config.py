from collections.abc import Mapping
from dataclasses import dataclass

_DEFAULT_SERVICE_NAME = "procuregraph-api"
_DEFAULT_EXCLUDED_URLS = "metrics,healthz"


@dataclass(frozen=True, slots=True)
class TelemetryConfig:
    """Hold deterministic telemetry settings assembled at the process boundary."""

    service_name: str
    excluded_urls: str
    langfuse_enabled: bool

    @classmethod
    def from_mapping(cls, environ: Mapping[str, str]) -> "TelemetryConfig":
        """Build telemetry settings without reading global process state."""
        public_key = environ.get("LANGFUSE_PUBLIC_KEY", "")
        secret_key = environ.get("LANGFUSE_SECRET_KEY", "")
        return cls(
            service_name=environ.get("OTEL_SERVICE_NAME", _DEFAULT_SERVICE_NAME),
            excluded_urls=environ.get(
                "OTEL_PYTHON_FASTAPI_EXCLUDED_URLS",
                _DEFAULT_EXCLUDED_URLS,
            ),
            langfuse_enabled=bool(public_key and secret_key),
        )
