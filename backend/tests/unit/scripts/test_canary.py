"""Fail-closed canary parsing and decision rows with an injected transport."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest

BUYER = "0x" + "11" * 20
SPARE = "0x" + "22" * 20
READY_ENV = {
    "MONAD_RPC_URL": "https://rpc.test",
    "MONAD_CHAIN_ID": "10143",
    "MONAD_USDC_ADDRESS": "0x" + "33" * 20,
    "X402_FACILITATOR_URL": "https://facilitator.test",
    "X402_BUYER_ADDRESS": BUYER,
    "X402_SPARE_BUYER_ADDRESS": SPARE,
}


def _load_script(name: str) -> ModuleType:
    path = Path(__file__).resolve().parents[4] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


canary = _load_script("canary")


class FakeTransport:
    def __init__(self) -> None:
        self.chain_id = "0x279f"
        self.supported: dict[str, object] = {
            "kinds": [{"x402Version": 2, "scheme": "exact", "network": "eip155:10143"}]
        }
        self.balances = {BUYER.lower(): 2_000_000, SPARE.lower(): 3_000_000}
        self.rpc_errors: dict[str, Exception] = {}
        self.balance_errors: set[str] = set()
        self.get_error: Exception | None = None

    def post_json(self, _url: str, body: Mapping[str, object]) -> dict[str, object]:
        method = body.get("method")
        if not isinstance(method, str):
            raise TypeError("missing method")
        if method in self.rpc_errors:
            raise self.rpc_errors[method]
        if method == "eth_chainId":
            return {"result": self.chain_id}
        params = body.get("params")
        if not isinstance(params, list) or not isinstance(params[0], dict):
            raise TypeError("invalid eth_call params")
        data = params[0].get("data")
        if not isinstance(data, str):
            raise TypeError("missing balance calldata")
        address = f"0x{data[-40:]}"
        if address in self.balance_errors:
            raise OSError("balance RPC unavailable")
        return {"result": hex(self.balances[address])}

    def get_json(self, _url: str) -> dict[str, object]:
        if self.get_error is not None:
            raise self.get_error
        return self.supported


def test_ready_canary_passes_every_row() -> None:
    output = io.StringIO()

    assert canary.main(READY_ENV, FakeTransport(), output) == 0
    assert output.getvalue().count("[PASS]") == 4
    assert output.getvalue().endswith("CANARY OK\n")


def _configure_failure(case: str, environment: dict[str, str], transport: FakeTransport) -> None:
    actions = {
        "chain_mismatch": lambda: setattr(transport, "chain_id", "0x1"),
        "chain_error": lambda: transport.rpc_errors.__setitem__("eth_chainId", OSError("no route")),
        "supported_shape": lambda: setattr(transport, "supported", {"kinds": "eip155:10143 exact"}),
        "supported_error": lambda: setattr(transport, "get_error", OSError("no route")),
        "buyer_missing": lambda: environment.pop("X402_BUYER_ADDRESS"),
        "spare_missing": lambda: environment.__setitem__("X402_SPARE_BUYER_ADDRESS", "  "),
        "buyer_low": lambda: transport.balances.__setitem__(BUYER.lower(), 1_999_999),
        "buyer_invalid": lambda: environment.__setitem__("X402_BUYER_ADDRESS", "not-an-address"),
        "spare_rpc_error": lambda: transport.balance_errors.add(SPARE.lower()),
    }
    actions[case]()


@pytest.mark.parametrize(
    ("case", "failed_row"),
    [
        ("chain_mismatch", "RPC chain 10143"),
        ("chain_error", "RPC chain 10143"),
        ("supported_shape", "Facilitator exact support"),
        ("supported_error", "Facilitator exact support"),
        ("buyer_missing", "Buyer wallet"),
        ("spare_missing", "Spare buyer wallet"),
        ("buyer_low", "Buyer wallet"),
        ("buyer_invalid", "Buyer wallet"),
        ("spare_rpc_error", "Spare buyer wallet"),
    ],
)
def test_every_failure_row_is_fail_closed(case: str, failed_row: str) -> None:
    environment = dict(READY_ENV)
    transport = FakeTransport()
    _configure_failure(case, environment, transport)
    output = io.StringIO()

    assert canary.main(environment, transport, output) == 1
    assert f"[FAIL] {failed_row}:" in output.getvalue()
    assert output.getvalue().endswith("CANARY FAILED\n")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"kinds": [7]},
        {"kinds": [{"x402Version": 1, "scheme": "exact", "network": "eip155:10143"}]},
        {"kinds": [{"x402Version": 2, "scheme": "upto", "network": "eip155:10143"}]},
        {"kinds": [{"x402Version": 2, "scheme": "exact", "network": "eip155:1"}]},
    ],
)
def test_supported_validation_rejects_malformed_or_wrong_kinds(
    payload: dict[str, object],
) -> None:
    assert not canary.supports_exact_network(payload, "eip155:10143")


def test_transport_validates_urls_and_json_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []

    def urlopen(request, timeout: int):
        seen.extend((request, timeout))
        return io.BytesIO(json.dumps({"result": "ok"}).encode())

    monkeypatch.setattr(canary.urllib.request, "urlopen", urlopen)
    transport = canary.UrllibJsonTransport()

    assert transport.get_json("https://example.test/supported") == {"result": "ok"}
    assert transport.post_json("http://example.test/rpc", {"method": "ping"}) == {"result": "ok"}
    assert len(seen) == 4
    with pytest.raises(ValueError, match="absolute HTTP"):
        transport.get_json("file:///tmp/secret")
    with pytest.raises(ValueError, match="absolute HTTP"):
        transport.post_json("relative", {})
    with pytest.raises(TypeError, match="JSON response"):
        canary._json_object([])
    with pytest.raises(TypeError, match="string keys"):
        canary._json_object({1: "bad"})


def test_rpc_rejects_error_and_non_string_result() -> None:
    config = canary.CanaryConfig.from_mapping(READY_ENV)

    class BrokenRpc(FakeTransport):
        def post_json(self, _url: str, _body: Mapping[str, object]) -> dict[str, object]:
            return {"error": "boom"}

    with pytest.raises(RuntimeError, match="RPC eth_chainId error"):
        canary._rpc(BrokenRpc(), config, "eth_chainId", [])

    class MissingResult(FakeTransport):
        def post_json(self, _url: str, _body: Mapping[str, object]) -> dict[str, object]:
            return {"result": 7}

    with pytest.raises(TypeError, match="result must be a string"):
        canary._rpc(MissingResult(), config, "eth_chainId", [])


def test_main_can_resolve_default_process_boundaries(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeTransport()
    monkeypatch.setattr(canary, "UrllibJsonTransport", lambda: fake)
    monkeypatch.setattr(canary.os, "environ", READY_ENV)

    assert canary.main() == 0
    assert "CANARY OK" in capsys.readouterr().out
