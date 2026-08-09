#!/usr/bin/env python3
"""Explore Rain's fiat-to-crypto payment routes outside ProcureGraph product scope.

EXPERIMENTAL EXPLORATION — NOT PRODUCT SCOPE. Retained as proven research pending a
higher-authority product-spec addendum; the supported demo does not use treasury funding.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final, cast

import httpx

SANDBOX_BASE_URL: Final = "https://api-dev.raincards.xyz/v1"
ACCOUNT_NICKNAME: Final = "ProcureGraph treasury smoke"
ROUTE_IDEMPOTENCY_KEY: Final = "procuregraph-treasury-route-v1"
SIMULATION_IDEMPOTENCY_KEY: Final = "procuregraph-treasury-simulation-v1"
MINIMUM_SIMULATION_AMOUNT: Final = Decimal("2")
TRANSFER_POLL_ATTEMPTS: Final = 30
EVM_ADDRESS: Final = re.compile(r"0x[a-fA-F0-9]{40}")

JsonObject = dict[str, object]
Sleeper = Callable[[float], Awaitable[None]]


class RainTreasurySmokeError(RuntimeError):
    """A live response could not prove the expected treasury lifecycle."""


@dataclass(frozen=True, slots=True)
class RawExchange:
    """Verbatim JSON bytes sent to and received from one Rain endpoint."""

    step: str
    method: str
    path: str
    status_code: int
    request_raw_json: str | None
    response_raw_json: str


@dataclass(frozen=True, slots=True)
class TreasurySmokeEvidence:
    """Identifiers and raw exchanges proving the live onramp lifecycle."""

    scope: str
    payment_account_id: str
    payment_route_id: str
    simulation_submitted: bool
    simulation_id: str | None
    provider_deposit_id: str | None
    transfer_transaction_id: str
    exchanges: tuple[RawExchange, ...]


@dataclass(frozen=True, slots=True)
class _SmokeSettings:
    base_url: str
    api_key: str
    user_id: str
    destination_address: str
    amount: str


@dataclass(frozen=True, slots=True)
class _RequestOptions:
    query: Mapping[str, str | int] | None = None
    payload: JsonObject | None = None
    headers: Mapping[str, str] | None = None


class _SmokeClient:
    def __init__(
        self,
        settings: _SmokeSettings,
        transport: httpx.AsyncBaseTransport | None,
    ) -> None:
        self.exchanges: list[RawExchange] = []
        self._http = httpx.AsyncClient(
            base_url=settings.base_url,
            headers={"Api-Key": settings.api_key, "Accept": "application/json"},
            timeout=20,
            transport=transport,
        )

    async def request(
        self,
        step: str,
        method: str,
        path: str,
        options: _RequestOptions | None = None,
    ) -> object:
        """Send exact JSON bytes and retain them with Rain's verbatim response."""
        request_options = options or _RequestOptions()
        raw_request = (
            None
            if request_options.payload is None
            else json.dumps(request_options.payload, sort_keys=True, separators=(",", ":"))
        )
        request_headers = dict(request_options.headers or {})
        if raw_request is not None:
            request_headers["Content-Type"] = "application/json"
        response = await self._http.request(
            method,
            path,
            params=request_options.query,
            content=raw_request,
            headers=request_headers,
        )
        self.exchanges.append(
            RawExchange(
                step=step,
                method=method,
                path=response.request.url.raw_path.decode(),
                status_code=response.status_code,
                request_raw_json=raw_request,
                response_raw_json=response.text,
            )
        )
        if response.is_error:
            raise RainTreasurySmokeError(
                f"{step} returned HTTP {response.status_code}: {response.text}"
            )
        try:
            return cast(object, response.json())
        except ValueError as error:
            raise RainTreasurySmokeError(f"{step} returned non-JSON success") from error

    async def aclose(self) -> None:
        await self._http.aclose()


async def run(
    environ: Mapping[str, str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    sleeper: Sleeper = asyncio.sleep,
) -> TreasurySmokeEvidence:
    """Create/reuse an account and route, simulate funding, and read the transfer."""
    settings = _settings(environ)
    client = _SmokeClient(settings, transport)
    try:
        account_id = await _ensure_payment_account(client, settings.user_id)
        route_id = await _ensure_payment_route(
            client,
            user_id=settings.user_id,
            destination_address=settings.destination_address,
        )
        transfer_listing = await client.request(
            "list transfers before simulation",
            "GET",
            "/issuing/transactions",
            _RequestOptions(query={"type": "transfer", "limit": 100}),
        )
        prior_transfers = _transaction_ids(transfer_listing)
        transfer_id = _matching_transfer(
            transfer_listing,
            destination_address=settings.destination_address,
            amount=settings.amount,
        )
        simulation_id: str | None = None
        provider_deposit_id: str | None = None
        simulation_submitted = transfer_id is None
        if transfer_id is None:
            simulation = _object(
                await client.request(
                    "simulate payment route",
                    "POST",
                    "/simulate/payment-routes",
                    _RequestOptions(
                        payload={"paymentRouteId": route_id, "amount": settings.amount},
                        headers={"Idempotency-Key": SIMULATION_IDEMPOTENCY_KEY},
                    ),
                ),
                "payment-route simulation",
            )
            simulation_id, provider_deposit_id = _simulation_provenance(simulation)
            transfer_id = await _wait_for_new_transfer(client, prior_transfers, sleeper)
        await client.request(
            "read payment account",
            "GET",
            f"/payment-accounts/{account_id}",
        )
        await client.request(
            "read payment route",
            "GET",
            f"/payment-routes/{route_id}",
        )
        await client.request(
            "read transfer transaction",
            "GET",
            f"/issuing/transactions/{transfer_id}",
        )
        return TreasurySmokeEvidence(
            scope=f"userId:{settings.user_id}",
            payment_account_id=account_id,
            payment_route_id=route_id,
            simulation_submitted=simulation_submitted,
            simulation_id=simulation_id,
            provider_deposit_id=provider_deposit_id,
            transfer_transaction_id=transfer_id,
            exchanges=tuple(client.exchanges),
        )
    finally:
        await client.aclose()


async def _ensure_payment_account(client: _SmokeClient, user_id: str) -> str:
    listed = await client.request(
        "probe payment accounts",
        "GET",
        "/payment-accounts",
        _RequestOptions(query={"userId": user_id}),
    )
    for account in _objects(listed, "payment accounts"):
        if account.get("nickname") == ACCOUNT_NICKNAME:
            return _required_string(account, "id")
    created = _object(
        await client.request(
            "create payment account",
            "POST",
            "/payment-accounts",
            _RequestOptions(payload=_payment_account_payload(user_id)),
        ),
        "created payment account",
    )
    return _required_string(created, "id")


async def _ensure_payment_route(
    client: _SmokeClient,
    *,
    user_id: str,
    destination_address: str,
) -> str:
    source: JsonObject = {"currency": "usd", "rail": "ach"}
    destination: JsonObject = {
        "currency": "usdc",
        "rail": "base",
        "address": {"type": "onchain", "address": destination_address},
    }
    listed = await client.request(
        "probe payment routes",
        "GET",
        "/payment-routes",
        _RequestOptions(query={"userId": user_id, "limit": 100}),
    )
    routes = _object(listed, "payment routes response").get("paymentRoutes")
    for route in _objects(routes, "payment routes"):
        if route.get("source") == source and route.get("destination") == destination:
            return _required_string(route, "id")
    created = _object(
        await client.request(
            "create payment route",
            "POST",
            "/payment-routes",
            _RequestOptions(
                payload={
                    "userId": user_id,
                    "source": source,
                    "destination": destination,
                },
                headers={"Idempotency-Key": ROUTE_IDEMPOTENCY_KEY},
            ),
        ),
        "created payment route",
    )
    return _required_string(created, "id")


async def _wait_for_new_transfer(
    client: _SmokeClient,
    prior_ids: set[str],
    sleeper: Sleeper,
) -> str:
    for attempt in range(TRANSFER_POLL_ATTEMPTS):
        payload = await client.request(
            f"poll transfer transaction {attempt + 1}",
            "GET",
            "/issuing/transactions",
            _RequestOptions(query={"type": "transfer", "limit": 100}),
        )
        for transaction_id in _transaction_ids(payload) - prior_ids:
            return transaction_id
        if attempt + 1 < TRANSFER_POLL_ATTEMPTS:
            await sleeper(1)
    raise RainTreasurySmokeError("simulated payment route did not produce a readable transfer")


def _payment_account_payload(user_id: str) -> JsonObject:
    address: JsonObject = {
        "addressLine1": "123 Main St",
        "city": "New York",
        "region": "NY",
        "postalCode": "10001",
        "countryCode": "US",
    }
    bank_address: JsonObject = {
        "addressLine1": "456 Bank Ave",
        "city": "New York",
        "region": "NY",
        "postalCode": "10002",
        "countryCode": "US",
    }
    return {
        "type": "externalFiatAccount",
        "userId": user_id,
        "nickname": ACCOUNT_NICKNAME,
        "externalFiatAccount": {
            "currency": "usd",
            "rail": "ach",
            "thirdParty": False,
            "beneficiaryFirstName": "ProcureGraph",
            "beneficiaryLastName": "Sandbox",
            "beneficiaryType": "individual",
            "beneficiaryAddress": address,
            "bankName": "Test Bank",
            "bankAddress": bank_address,
            "accountNumber": "123456789",
            "routingNumber": "021000021",
            "bankAccountType": "checking",
        },
    }


def _transaction_ids(payload: object) -> set[str]:
    return {
        _required_string(transaction, "id")
        for transaction in _objects(payload, "transfer transactions")
        if transaction.get("type") == "transfer"
    }


def _matching_transfer(
    payload: object,
    *,
    destination_address: str,
    amount: str,
) -> str | None:
    expected_destination: JsonObject = {
        "currency": "usdc",
        "rail": "base",
        "address": {"type": "onchain", "address": destination_address},
    }
    expected_source = {"amount": amount, "currency": "usd", "rail": "ach"}
    for transaction in _objects(payload, "transfer transactions"):
        transfer = transaction.get("transfer")
        if not isinstance(transfer, dict):
            continue
        source = transfer.get("source")
        if (
            isinstance(source, dict)
            and all(source.get(key) == value for key, value in expected_source.items())
            and transfer.get("destination") == expected_destination
        ):
            return _required_string(transaction, "id")
    return None


def _simulation_provenance(simulation: JsonObject) -> tuple[str | None, str | None]:
    if simulation == {"success": True}:
        return None, None
    if simulation.get("flow") != "usd_onramp" or simulation.get("status") != "accepted":
        raise RainTreasurySmokeError("payment-route simulation was not an accepted onramp")
    provider = _object(simulation.get("provider"), "simulation provider")
    return (
        _required_string(simulation, "simulationId"),
        _required_string(provider, "accountProviderDepositId"),
    )


def _object(value: object, label: str) -> JsonObject:
    if not isinstance(value, dict):
        raise RainTreasurySmokeError(f"{label} was not a JSON object")
    return cast(JsonObject, value)


def _objects(value: object, label: str) -> tuple[JsonObject, ...]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise RainTreasurySmokeError(f"{label} was not a JSON object array")
    return tuple(cast(JsonObject, item) for item in value)


def _required_string(value: JsonObject, key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise RainTreasurySmokeError(f"Rain response is missing string {key}")
    return item


def _settings(environ: Mapping[str, str]) -> _SmokeSettings:
    _require_live_flag(environ)
    values = _required_values(environ)
    base_url = _sandbox_base_url(environ)
    address = values["X402_SPARE_BUYER_ADDRESS"]
    if EVM_ADDRESS.fullmatch(address) is None:
        raise ValueError("X402_SPARE_BUYER_ADDRESS must be a 20-byte EVM address")
    return _SmokeSettings(
        base_url=base_url,
        api_key=values["RAIN_API_KEY"],
        user_id=values["RAIN_USER_ID"],
        destination_address=address,
        amount=_simulation_amount(environ),
    )


def _require_live_flag(environ: Mapping[str, str]) -> None:
    if environ.get("LIVE_RAIN_SANDBOX", "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        raise ValueError("LIVE_RAIN_SANDBOX=1 is required for this explicit live smoke")


def _required_values(environ: Mapping[str, str]) -> dict[str, str]:
    values = {
        name: environ.get(name, "").strip()
        for name in ("RAIN_API_KEY", "RAIN_USER_ID", "X402_SPARE_BUYER_ADDRESS")
    }
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise ValueError(f"Rain treasury smoke requires: {', '.join(missing)}")
    return values


def _sandbox_base_url(environ: Mapping[str, str]) -> str:
    base_url = environ.get("RAIN_API_BASE_URL", SANDBOX_BASE_URL).strip().rstrip("/")
    if base_url.endswith("/issuing"):
        base_url = base_url.removesuffix("/issuing")
    if base_url != SANDBOX_BASE_URL:
        raise ValueError(f"Rain treasury smoke only permits {SANDBOX_BASE_URL}")
    return base_url


def _simulation_amount(environ: Mapping[str, str]) -> str:
    amount = environ.get("RAIN_TREASURY_SMOKE_AMOUNT", "2.00").strip()
    try:
        parsed_amount = Decimal(amount)
    except InvalidOperation as error:
        raise ValueError("RAIN_TREASURY_SMOKE_AMOUNT must be a decimal string") from error
    if not parsed_amount.is_finite() or parsed_amount < MINIMUM_SIMULATION_AMOUNT:
        raise ValueError("RAIN_TREASURY_SMOKE_AMOUNT must be at least 2.00")
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", amount) is None:
        raise ValueError("RAIN_TREASURY_SMOKE_AMOUNT must use unsigned decimal notation")
    return amount


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> int:
    """Load local sandbox configuration and print the complete proof as JSON."""
    _load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    evidence = asyncio.run(run(os.environ))
    sys.stdout.write(json.dumps(asdict(evidence), indent=2) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover - operational entrypoint
    raise SystemExit(main())
