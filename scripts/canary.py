#!/usr/bin/env python3
"""Fail-closed daily checks for Monad, the facilitator, and both buyer wallets."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, TextIO, cast
from urllib.parse import urlsplit

DEFAULT_RPC_URL = "https://testnet-rpc.monad.xyz"
DEFAULT_FACILITATOR_URL = "https://x402-facilitator.molandak.org"
DEFAULT_USDC_ADDRESS = "0x534b2f3A21130d7a60830c2Df862319e593943A3"
DEFAULT_CHAIN_ID = 10143
X402_VERSION = 2
MIN_USDC = 2_000_000  # $2.00 in 6-decimal base units

_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}\Z")
_HEADERS = {"Content-Type": "application/json", "User-Agent": "procuregraph-canary/1.0"}

JsonObject = dict[str, object]


class JsonTransport(Protocol):
    """The two HTTP operations the canary needs, injectable for failure tests."""

    def post_json(self, url: str, body: Mapping[str, object]) -> JsonObject: ...

    def get_json(self, url: str) -> JsonObject: ...


class UrllibJsonTransport:
    """Small stdlib JSON transport restricted to HTTP(S) endpoints."""

    def post_json(self, url: str, body: Mapping[str, object]) -> JsonObject:
        _require_http_url(url)
        request = urllib.request.Request(  # noqa: S310 - scheme validated immediately above
            url,
            data=json.dumps(dict(body)).encode(),
            headers=_HEADERS,
        )
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
            return _json_object(json.load(response))

    def get_json(self, url: str) -> JsonObject:
        _require_http_url(url)
        request = urllib.request.Request(  # noqa: S310 - scheme validated immediately above
            url, headers=_HEADERS
        )
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
            return _json_object(json.load(response))


@dataclass(frozen=True, slots=True)
class CanaryConfig:
    """Typed process-boundary values for the four readiness rows."""

    rpc_url: str
    facilitator_url: str
    usdc_address: str
    expected_chain_id: int
    buyer_address: str | None
    spare_buyer_address: str | None

    @classmethod
    def from_mapping(cls, environ: Mapping[str, str]) -> CanaryConfig:
        """Parse configuration without consulting ambient globals in tests."""
        return cls(
            rpc_url=environ.get("MONAD_RPC_URL", DEFAULT_RPC_URL),
            facilitator_url=environ.get("X402_FACILITATOR_URL", DEFAULT_FACILITATOR_URL),
            usdc_address=environ.get("MONAD_USDC_ADDRESS", DEFAULT_USDC_ADDRESS),
            expected_chain_id=int(environ.get("MONAD_CHAIN_ID", str(DEFAULT_CHAIN_ID))),
            buyer_address=_optional_value(environ.get("X402_BUYER_ADDRESS")),
            spare_buyer_address=_optional_value(environ.get("X402_SPARE_BUYER_ADDRESS")),
        )


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One independently reportable readiness assertion."""

    name: str
    passed: bool
    detail: str


def _optional_value(value: str | None) -> str | None:
    stripped = value.strip() if value is not None else ""
    return stripped or None


def _require_http_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"canary URL must be absolute HTTP(S): {url!r}")


def _json_object(raw: object) -> JsonObject:
    if not isinstance(raw, dict) or not all(isinstance(key, str) for key in raw):
        raise TypeError("JSON response must be an object with string keys")
    return cast(JsonObject, raw)


def _rpc(
    transport: JsonTransport,
    config: CanaryConfig,
    method: str,
    params: list[object],
) -> str:
    response = transport.post_json(
        config.rpc_url,
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )
    if "error" in response:
        raise RuntimeError(f"RPC {method} error: {response['error']}")
    result = response.get("result")
    if not isinstance(result, str):
        raise TypeError(f"RPC {method} result must be a string")
    return result


def _usdc_balance(transport: JsonTransport, config: CanaryConfig, address: str) -> int:
    if _ADDRESS.fullmatch(address) is None:
        raise ValueError("wallet address must be 0x followed by 40 hexadecimal characters")
    data = "0x70a08231" + address.lower().removeprefix("0x").rjust(64, "0")
    result = _rpc(
        transport,
        config,
        "eth_call",
        [{"to": config.usdc_address, "data": data}, "latest"],
    )
    return int(result, 16)


def supports_exact_network(payload: Mapping[str, object], network: str) -> bool:
    """Return true only for a structurally valid matching `/supported` kind."""
    kinds = payload.get("kinds")
    if not isinstance(kinds, list):
        return False
    return any(
        isinstance(kind, dict)
        and kind.get("x402Version") == X402_VERSION
        and kind.get("scheme") == "exact"
        and kind.get("network") == network
        for kind in kinds
    )


def _chain_result(transport: JsonTransport, config: CanaryConfig) -> CheckResult:
    try:
        actual = int(_rpc(transport, config, "eth_chainId", []), 16)
    except Exception as error:
        return CheckResult("RPC chain 10143", False, f"unreachable or invalid: {error}")
    passed = actual == config.expected_chain_id
    return CheckResult(
        "RPC chain 10143",
        passed,
        f"chain id {actual}" if passed else f"chain id {actual} != {config.expected_chain_id}",
    )


def _facilitator_result(transport: JsonTransport, config: CanaryConfig) -> CheckResult:
    try:
        payload = transport.get_json(f"{config.facilitator_url.rstrip('/')}/supported")
    except Exception as error:
        return CheckResult("Facilitator exact support", False, f"unreachable or invalid: {error}")
    passed = supports_exact_network(payload, f"eip155:{config.expected_chain_id}")
    detail = "matching structured kind" if passed else "missing x402 v2 exact network kind"
    return CheckResult("Facilitator exact support", passed, detail)


def _wallet_result(
    transport: JsonTransport,
    config: CanaryConfig,
    name: str,
    address: str | None,
) -> CheckResult:
    if address is None:
        return CheckResult(name, False, "required wallet address is missing")
    try:
        balance = _usdc_balance(transport, config, address)
    except Exception as error:
        return CheckResult(name, False, f"balance check failed: {error}")
    passed = balance >= MIN_USDC
    detail = f"{balance / 1_000_000:.2f} USDC"
    return CheckResult(name, passed, detail if passed else f"{detail}; minimum is 2.00 USDC")


def evaluate(transport: JsonTransport, config: CanaryConfig) -> tuple[CheckResult, ...]:
    """Evaluate every readiness row without short-circuiting later failures."""
    return (
        _chain_result(transport, config),
        _facilitator_result(transport, config),
        _wallet_result(transport, config, "Buyer wallet", config.buyer_address),
        _wallet_result(transport, config, "Spare buyer wallet", config.spare_buyer_address),
    )


def render(results: tuple[CheckResult, ...]) -> str:
    """Render deterministic human-readable output for cron and local use."""
    lines = [
        f"[{'PASS' if result.passed else 'FAIL'}] {result.name}: {result.detail}"
        for result in results
    ]
    lines.append("CANARY OK" if all(result.passed for result in results) else "CANARY FAILED")
    return "\n".join(lines) + "\n"


def main(
    environ: Mapping[str, str] | None = None,
    transport: JsonTransport | None = None,
    output: TextIO | None = None,
) -> int:
    """Run all rows; absent wallets and malformed external responses fail closed."""
    config = CanaryConfig.from_mapping(os.environ if environ is None else environ)
    results = evaluate(UrllibJsonTransport() if transport is None else transport, config)
    (sys.stdout if output is None else output).write(render(results))
    return 0 if all(result.passed for result in results) else 1


if __name__ == "__main__":  # pragma: no cover - exercised by `make canary`
    raise SystemExit(main())
