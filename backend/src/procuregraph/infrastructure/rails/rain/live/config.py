"""Fail-closed process-boundary configuration for the live Rain adapter."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import urlparse

DEFAULT_API_BASE_URL: Final = "https://api-dev.raincards.xyz/v1/issuing"
DEFAULT_SANDBOX_API_BASE_URL: Final = "https://api-dev.raincards.xyz/v1"
DEFAULT_SIGNATURE_HEADER: Final = "X-Rain-Signature"
DEFAULT_TIMESTAMP_HEADER: Final = "X-Rain-Timestamp"
DEFAULT_WEBHOOK_ALGORITHM: Final = "hmac-sha256"
DEFAULT_IDEMPOTENCY_HEADER: Final = "Idempotency-Key"
DEFAULT_SESSIONID_PUBLIC_KEY_PATH: Final = (
    Path(__file__).resolve().parents[7]
    / "docs"
    / "research"
    / "rain-sandbox"
    / "sandbox-sessionid-public-key.pem"
)
_TRUE_FLAGS: Final = frozenset({"1", "true", "yes", "on"})
_FALSE_FLAGS: Final = frozenset({"0", "false", "no", "off"})


@dataclass(frozen=True, slots=True)
class RainLiveConfig:
    """All Rain runtime inputs, validated before live mode can make a request."""

    api_base_url: str
    api_key: str
    user_id: str
    company_id: str
    product_id: str
    product_ref: str
    webhook_secret: str
    webhook_signature_header: str = DEFAULT_SIGNATURE_HEADER
    webhook_timestamp_header: str = DEFAULT_TIMESTAMP_HEADER
    webhook_algorithm: str = DEFAULT_WEBHOOK_ALGORITHM
    webhook_tolerance_seconds: int = 300
    idempotency_header: str = DEFAULT_IDEMPOTENCY_HEADER
    http_timeout_seconds: float = 10.0
    authorization_simulator_url: str = ""
    conformance_allowed_merchant_id: str = ""
    conformance_mismatch_merchant_id: str = ""
    scoped_sandbox_mode: bool = False
    collateral_contract_id: str = ""
    team_id: str = ""
    sessionid_public_key_path: Path = DEFAULT_SESSIONID_PUBLIC_KEY_PATH

    @classmethod
    def from_mapping(cls, environ: Mapping[str, str], *, live_mode: bool) -> RainLiveConfig:
        """Read every Rain inventory value and reject incomplete live configuration."""
        scoped_sandbox_mode = _flag(environ, "LIVE_RAIN_SANDBOX")
        default_base_url = (
            DEFAULT_SANDBOX_API_BASE_URL if scoped_sandbox_mode else DEFAULT_API_BASE_URL
        )
        config = cls(
            api_base_url=_base_url(
                environ.get("RAIN_API_BASE_URL", default_base_url),
                scoped_sandbox_mode=scoped_sandbox_mode,
            ),
            api_key=environ.get("RAIN_API_KEY", "").strip(),
            user_id=environ.get("RAIN_USER_ID", "").strip(),
            company_id=environ.get("RAIN_COMPANY_ID", "").strip(),
            product_id=environ.get("RAIN_PRODUCT_ID", "").strip(),
            product_ref=environ.get("RAIN_PRODUCT_REF", "").strip(),
            webhook_secret=environ.get("RAIN_WEBHOOK_SECRET", "").strip(),
            webhook_signature_header=environ.get(
                "RAIN_WEBHOOK_SIGNATURE_HEADER", DEFAULT_SIGNATURE_HEADER
            ).strip(),
            webhook_timestamp_header=environ.get(
                "RAIN_WEBHOOK_TIMESTAMP_HEADER", DEFAULT_TIMESTAMP_HEADER
            ).strip(),
            webhook_algorithm=environ.get("RAIN_WEBHOOK_ALGORITHM", DEFAULT_WEBHOOK_ALGORITHM)
            .strip()
            .lower(),
            webhook_tolerance_seconds=_positive_int(environ, "RAIN_WEBHOOK_TOLERANCE_SECONDS", 300),
            idempotency_header=environ.get(
                "RAIN_IDEMPOTENCY_HEADER", DEFAULT_IDEMPOTENCY_HEADER
            ).strip(),
            http_timeout_seconds=_positive_float(environ, "RAIN_HTTP_TIMEOUT_SECONDS", 10.0),
            authorization_simulator_url=environ.get("RAIN_AUTHORIZATION_SIMULATOR_URL", "").strip(),
            conformance_allowed_merchant_id=environ.get(
                "RAIN_CONFORMANCE_ALLOWED_MERCHANT_ID", ""
            ).strip(),
            conformance_mismatch_merchant_id=environ.get(
                "RAIN_CONFORMANCE_MISMATCH_MERCHANT_ID", ""
            ).strip(),
            scoped_sandbox_mode=scoped_sandbox_mode,
            collateral_contract_id=environ.get("RAIN_COLLATERAL_CONTRACT_ID", "").strip(),
            team_id=environ.get("RAIN_TEAM_ID", "").strip(),
            sessionid_public_key_path=Path(
                environ.get(
                    "RAIN_SESSIONID_PUBLIC_KEY_PATH",
                    str(DEFAULT_SESSIONID_PUBLIC_KEY_PATH),
                )
            ),
        )
        config._validate(live_mode=live_mode)
        return config

    def _validate(self, *, live_mode: bool) -> None:
        if self.webhook_algorithm not in {"hmac-sha256", "hmac-sha512"}:
            raise ValueError("RAIN_WEBHOOK_ALGORITHM must be hmac-sha256 or hmac-sha512")
        if not self.webhook_signature_header or not self.webhook_timestamp_header:
            raise ValueError("Rain webhook header names must not be empty")
        if not self.idempotency_header:
            raise ValueError("RAIN_IDEMPOTENCY_HEADER must not be empty")
        parsed = urlparse(self.api_base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("RAIN_API_BASE_URL must be an absolute HTTP(S) URL")
        if not live_mode:
            return
        if parsed.scheme != "https":
            raise ValueError("live Rain mode requires an HTTPS RAIN_API_BASE_URL")
        self._validate_live_inventory()

    def _validate_live_inventory(self) -> None:
        required = (
            (
                ("RAIN_API_KEY", self.api_key),
                ("RAIN_USER_ID", self.user_id),
            )
            if self.scoped_sandbox_mode
            else (
                ("RAIN_API_KEY", self.api_key),
                ("RAIN_USER_ID", self.user_id),
                ("RAIN_COMPANY_ID", self.company_id),
                ("RAIN_WEBHOOK_SECRET", self.webhook_secret),
            )
        )
        missing = [name for name, value in required if not value]
        if not self.scoped_sandbox_mode and not self.product_id and not self.product_ref:
            missing.append("RAIN_PRODUCT_ID or RAIN_PRODUCT_REF")
        if missing:
            raise ValueError(f"live Rain mode requires: {', '.join(missing)}")
        if self.scoped_sandbox_mode and not self.sessionid_public_key_path.is_file():
            raise ValueError("LIVE_RAIN_SANDBOX requires a readable RAIN_SESSIONID_PUBLIC_KEY_PATH")


def _base_url(value: str, *, scoped_sandbox_mode: bool) -> str:
    normalized = value.rstrip("/")
    if scoped_sandbox_mode and normalized.endswith("/issuing"):
        return normalized.removesuffix("/issuing")
    return normalized


def _flag(environ: Mapping[str, str], name: str) -> bool:
    raw = environ.get(name)
    if raw is None or not raw.strip():
        return False
    normalized = raw.strip().lower()
    if normalized in _TRUE_FLAGS:
        return True
    if normalized in _FALSE_FLAGS:
        return False
    raise ValueError(f"{name} must be a boolean (true/false, yes/no, on/off, or 1/0)")


def _positive_int(environ: Mapping[str, str], name: str, default: int) -> int:
    raw = environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer") from error
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _positive_float(environ: Mapping[str, str], name: str, default: float) -> float:
    raw = environ.get(name, str(default))
    try:
        value = float(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a number") from error
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


__all__ = ["RainLiveConfig"]
