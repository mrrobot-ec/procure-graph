"""The Rain treasury smoke is safe to rerun and retains raw HTTP evidence."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import httpx
import pytest


def _load_script() -> ModuleType:
    path = (
        Path(__file__).resolve().parents[4] / "scripts" / "experimental" / "rain_treasury_smoke.py"
    )
    spec = importlib.util.spec_from_file_location("rain_treasury_smoke", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


smoke = _load_script()

USER_ID = "11111111-1111-1111-1111-111111111111"
ADDRESS = "0x1234567890abcdef1234567890abcdef12345678"
ACCOUNT_ID = "22222222-2222-2222-2222-222222222222"
ROUTE_ID = "33333333-3333-3333-3333-333333333333"
TRANSFER_ID = "44444444-4444-4444-4444-444444444444"


def environment(**overrides: str) -> dict[str, str]:
    values = {
        "LIVE_RAIN_SANDBOX": "1",
        "RAIN_API_BASE_URL": smoke.SANDBOX_BASE_URL,
        "RAIN_API_KEY": "test-key",
        "RAIN_USER_ID": USER_ID,
        "X402_SPARE_BUYER_ADDRESS": ADDRESS,
    }
    values.update(overrides)
    return values


def payment_account() -> dict[str, object]:
    return {
        "id": ACCOUNT_ID,
        "userId": USER_ID,
        "nickname": smoke.ACCOUNT_NICKNAME,
        "type": "externalFiatAccount",
    }


def payment_route() -> dict[str, object]:
    return {
        "id": ROUTE_ID,
        "userId": USER_ID,
        "status": "active",
        "source": {"currency": "usd", "rail": "ach"},
        "destination": {
            "currency": "usdc",
            "rail": "base",
            "address": {"type": "onchain", "address": ADDRESS},
        },
    }


def transfer(transaction_id: str = TRANSFER_ID) -> dict[str, object]:
    return {
        "id": transaction_id,
        "type": "transfer",
        "transfer": {
            "source": {
                "amount": "2.00",
                "currency": "usd",
                "rail": "ach",
                "referenceId": "123",
            },
            "destination": payment_route()["destination"],
            "status": "processing",
        },
    }


class FreshRainStub:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.transfer_lists = 0
        self.responses: dict[tuple[str, str], tuple[int, object]] = {
            ("GET", "/v1/payment-accounts"): (200, [{"nickname": "different"}]),
            ("POST", "/v1/payment-accounts"): (201, payment_account()),
            ("GET", "/v1/payment-routes"): (
                200,
                {
                    "paymentRoutes": [
                        {"source": {"currency": "usd", "rail": "wire"}, "destination": {}}
                    ]
                },
            ),
            ("POST", "/v1/payment-routes"): (200, payment_route()),
            ("POST", "/v1/simulate/payment-routes"): (202, {"success": True}),
            ("GET", f"/v1/payment-accounts/{ACCOUNT_ID}"): (200, payment_account()),
            ("GET", f"/v1/payment-routes/{ROUTE_ID}"): (200, payment_route()),
            ("GET", f"/v1/issuing/transactions/{TRANSFER_ID}"): (200, transfer()),
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/issuing/transactions"):
            self.transfer_lists += 1
            transactions = [transfer()] if self.transfer_lists == 3 else []
            return httpx.Response(200, json=transactions)
        try:
            status, payload = self.responses[(request.method, path)]
        except KeyError as error:
            raise AssertionError(f"unexpected request: {request.method} {request.url}") from error
        return httpx.Response(status, json=payload)


async def test_fresh_smoke_creates_simulates_polls_and_reads_raw_evidence() -> None:
    stub = FreshRainStub()
    sleeps: list[float] = []

    async def sleeper(delay: float) -> None:
        sleeps.append(delay)

    evidence = await smoke.run(
        environment(),
        transport=httpx.MockTransport(stub),
        sleeper=sleeper,
    )

    assert evidence.payment_account_id == ACCOUNT_ID
    assert evidence.payment_route_id == ROUTE_ID
    assert evidence.simulation_submitted is True
    assert evidence.simulation_id is None
    assert evidence.provider_deposit_id is None
    assert evidence.transfer_transaction_id == TRANSFER_ID
    assert sleeps == [1]
    account_request = next(
        request
        for request in stub.requests
        if request.method == "POST" and request.url.path.endswith("/payment-accounts")
    )
    assert json.loads(account_request.content)["externalFiatAccount"]["routingNumber"] == (
        "021000021"
    )
    route_request = next(
        request
        for request in stub.requests
        if request.method == "POST" and request.url.path.endswith("/payment-routes")
    )
    route_body = json.loads(route_request.content)
    assert route_body["userId"] == USER_ID
    assert "companyId" not in route_body
    assert "paymentAccount" not in route_request.content.decode()
    simulation = next(item for item in evidence.exchanges if item.step == "simulate payment route")
    assert simulation.status_code == 202
    assert simulation.response_raw_json == '{"success":true}'
    assert simulation.request_raw_json == (f'{{"amount":"2.00","paymentRouteId":"{ROUTE_ID}"}}')


async def test_existing_matching_records_are_read_without_repeating_mutations() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        path = request.url.path
        if path.endswith("/payment-accounts"):
            return httpx.Response(200, json=[payment_account()])
        if path.endswith("/payment-routes"):
            return httpx.Response(200, json={"paymentRoutes": [payment_route()]})
        if path.endswith("/issuing/transactions"):
            return httpx.Response(200, json=[transfer()])
        if f"/payment-accounts/{ACCOUNT_ID}" in path:
            return httpx.Response(200, json=payment_account())
        if f"/payment-routes/{ROUTE_ID}" in path:
            return httpx.Response(200, json=payment_route())
        if f"/issuing/transactions/{TRANSFER_ID}" in path:
            return httpx.Response(200, json=transfer())
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    evidence = await smoke.run(environment(), transport=httpx.MockTransport(handler))

    assert evidence.simulation_submitted is False
    assert evidence.transfer_transaction_id == TRANSFER_ID
    assert all(request.method == "GET" for request in requests)
    assert all(item.request_raw_json is None for item in evidence.exchanges)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"LIVE_RAIN_SANDBOX": "0"}, "LIVE_RAIN_SANDBOX"),
        ({"RAIN_API_KEY": "", "RAIN_USER_ID": ""}, "RAIN_API_KEY, RAIN_USER_ID"),
        ({"RAIN_API_BASE_URL": "https://rain.example/v1"}, "only permits"),
        ({"X402_SPARE_BUYER_ADDRESS": "not-an-address"}, "20-byte"),
        ({"RAIN_TREASURY_SMOKE_AMOUNT": "nope"}, "decimal string"),
        ({"RAIN_TREASURY_SMOKE_AMOUNT": "1.99"}, "at least"),
        ({"RAIN_TREASURY_SMOKE_AMOUNT": "NaN"}, "at least"),
        ({"RAIN_TREASURY_SMOKE_AMOUNT": "+2"}, "unsigned decimal"),
    ],
)
def test_settings_fail_closed(changes: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        smoke._settings(environment(**changes))


def test_settings_normalize_the_legacy_issuing_base_and_defaults() -> None:
    settings = smoke._settings(
        environment(
            LIVE_RAIN_SANDBOX="true",
            RAIN_API_BASE_URL=f"{smoke.SANDBOX_BASE_URL}/issuing/",
        )
    )
    assert settings.base_url == smoke.SANDBOX_BASE_URL
    assert settings.amount == "2.00"


async def test_client_records_http_errors_and_rejects_non_json_success() -> None:
    settings = smoke._settings(environment())
    responses = iter((httpx.Response(422, text="bad"), httpx.Response(200, text="not-json")))
    client = smoke._SmokeClient(
        settings,
        httpx.MockTransport(lambda _request: next(responses)),
    )
    try:
        with pytest.raises(smoke.RainTreasurySmokeError, match="HTTP 422"):
            await client.request("failure", "GET", "/failure")
        with pytest.raises(smoke.RainTreasurySmokeError, match="non-JSON"):
            await client.request("invalid", "GET", "/invalid")
    finally:
        await client.aclose()
    assert [exchange.response_raw_json for exchange in client.exchanges] == ["bad", "not-json"]


@pytest.mark.parametrize("value", [None, [], "bad"])
def test_object_rejects_non_objects(value: object) -> None:
    with pytest.raises(smoke.RainTreasurySmokeError, match="not a JSON object"):
        smoke._object(value, "thing")


@pytest.mark.parametrize("value", [None, {}, ["bad"]])
def test_objects_rejects_non_object_arrays(value: object) -> None:
    with pytest.raises(smoke.RainTreasurySmokeError, match="object array"):
        smoke._objects(value, "things")


@pytest.mark.parametrize("value", [{}, {"id": ""}, {"id": 1}])
def test_required_string_rejects_missing_empty_or_non_string_values(
    value: dict[str, object],
) -> None:
    with pytest.raises(smoke.RainTreasurySmokeError, match="missing string id"):
        smoke._required_string(value, "id")


def test_transfer_helpers_filter_and_match_only_the_expected_route() -> None:
    malformed = [
        {"id": "ignored", "type": "spend"},
        {"id": "wrong-1", "type": "transfer", "transfer": None},
        {"id": "wrong-2", "type": "transfer", "transfer": {"source": None}},
        {
            "id": "wrong-3",
            "type": "transfer",
            "transfer": {"source": {"amount": "9.00"}},
        },
        {
            "id": "wrong-4",
            "type": "transfer",
            "transfer": {
                "source": {"amount": "2.00", "currency": "usd", "rail": "ach"},
                "destination": {},
            },
        },
    ]
    payload = [*malformed, transfer()]
    assert smoke._transaction_ids(payload) == {
        "wrong-1",
        "wrong-2",
        "wrong-3",
        "wrong-4",
        TRANSFER_ID,
    }
    assert (
        smoke._matching_transfer(payload, destination_address=ADDRESS, amount="2.00") == TRANSFER_ID
    )
    assert smoke._matching_transfer(malformed, destination_address=ADDRESS, amount="2.00") is None


def test_documented_and_observed_simulation_provenance() -> None:
    assert smoke._simulation_provenance({"success": True}) == (None, None)
    documented = {
        "simulationId": "simulation-1",
        "flow": "usd_onramp",
        "status": "accepted",
        "provider": {"accountProviderDepositId": "deposit-1"},
    }
    assert smoke._simulation_provenance(documented) == ("simulation-1", "deposit-1")


@pytest.mark.parametrize(
    "payload",
    [
        {"flow": "usd_offramp", "status": "accepted"},
        {"flow": "usd_onramp", "status": "pending"},
    ],
)
def test_simulation_provenance_rejects_unaccepted_flows(payload: dict[str, object]) -> None:
    with pytest.raises(smoke.RainTreasurySmokeError, match="not an accepted onramp"):
        smoke._simulation_provenance(payload)


def test_simulation_provenance_requires_provider_object_and_ids() -> None:
    base = {"flow": "usd_onramp", "status": "accepted"}
    with pytest.raises(smoke.RainTreasurySmokeError, match="not a JSON object"):
        smoke._simulation_provenance(base)
    with pytest.raises(smoke.RainTreasurySmokeError, match="simulationId"):
        smoke._simulation_provenance({**base, "provider": {"accountProviderDepositId": "id"}})
    with pytest.raises(smoke.RainTreasurySmokeError, match="accountProviderDepositId"):
        smoke._simulation_provenance({**base, "simulationId": "simulation", "provider": {}})


async def test_transfer_poll_times_out_without_sleep_after_last_attempt(monkeypatch) -> None:
    monkeypatch.setattr(smoke, "TRANSFER_POLL_ATTEMPTS", 1)
    client = smoke._SmokeClient(
        smoke._settings(environment()),
        httpx.MockTransport(lambda _request: httpx.Response(200, json=[])),
    )
    sleeps: list[float] = []

    async def sleeper(delay: float) -> None:
        sleeps.append(delay)

    try:
        with pytest.raises(smoke.RainTreasurySmokeError, match="did not produce"):
            await smoke._wait_for_new_transfer(client, set(), sleeper)
    finally:
        await client.aclose()
    assert sleeps == []


def test_load_dotenv_handles_absence_comments_quotes_and_existing_values(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("EXISTING", "original")
    smoke._load_dotenv(tmp_path / "missing.env")
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "\n# comment\nnot-assignment\nEXISTING=replaced\nDOUBLE=\"two\"\nSINGLE='one'\n",
        encoding="utf-8",
    )
    smoke._load_dotenv(dotenv)
    assert smoke.os.environ["EXISTING"] == "original"
    assert smoke.os.environ["DOUBLE"] == "two"
    assert smoke.os.environ["SINGLE"] == "one"


def test_main_loads_environment_and_renders_evidence(monkeypatch, capsys) -> None:
    evidence = smoke.TreasurySmokeEvidence(
        scope=f"userId:{USER_ID}",
        payment_account_id=ACCOUNT_ID,
        payment_route_id=ROUTE_ID,
        simulation_submitted=True,
        simulation_id=None,
        provider_deposit_id=None,
        transfer_transaction_id=TRANSFER_ID,
        exchanges=(),
    )
    loaded: list[Path] = []

    async def fake_run(_environ):
        return evidence

    monkeypatch.setattr(smoke, "_load_dotenv", loaded.append)
    monkeypatch.setattr(smoke, "run", fake_run)

    assert smoke.main() == 0
    assert loaded[0].name == ".env"
    assert f'"payment_route_id": "{ROUTE_ID}"' in capsys.readouterr().out
