"""The Rain live smoke asserts both authorization outcomes before reporting."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from procuregraph.application.ports.card_issuance import IssuedCard


def _load_script() -> ModuleType:
    path = Path(__file__).resolve().parents[4] / "scripts" / "rain_live_enforcement_smoke.py"
    spec = importlib.util.spec_from_file_location("rain_live_enforcement_smoke", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


smoke = _load_script()


@dataclass
class FakePorts:
    statuses: tuple[SimpleNamespace, SimpleNamespace, SimpleNamespace]

    def __post_init__(self) -> None:
        self.simulator = self
        self.card_issuance = self
        self.authorizations = iter(self.statuses[:2])
        self.closed = False

    async def fund_collateral(self, contract_id: str, amount: int) -> str:
        assert contract_id == "contract"
        assert amount == 1_200
        return "fund-1"

    async def issue_card(self, request) -> IssuedCard:
        assert request.scope.merchant_lock == "legacybatch"
        return IssuedCard("card-1")

    async def authorize(self, card_id, merchant, amount, idempotency_key):
        assert card_id == "card-1"
        assert merchant.mcc in {"7372", "5947"}
        assert amount in {1, 1_000}
        assert idempotency_key
        return next(self.authorizations)

    async def settle(self, transaction_id: str, amount: int, idempotency_key: str):
        assert transaction_id == "tx-approved"
        assert amount == 1_000
        assert idempotency_key
        return self.statuses[2]

    async def aclose(self) -> None:
        self.closed = True


def decision(transaction_id: str, status: str, reason: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        transaction_id=transaction_id,
        status=status,
        declined_reason=reason,
        raw_json=f'{{"transactionId":"{transaction_id}","status":"{status}"}}',
    )


def ports(
    approved: str = "authorized",
    declined: str = "declined",
    reason: str | None = "blocked_mcc",
    settled: str = "settled",
) -> FakePorts:
    return FakePorts(
        (
            decision("tx-declined", declined, reason),
            decision("tx-approved", approved),
            decision("tx-approved", settled),
        )
    )


async def test_success_returns_verbatim_authorization_evidence(monkeypatch) -> None:
    fake = ports()
    monkeypatch.setattr(smoke, "build_live_rain", lambda _settings, **_kwargs: fake)

    evidence = await smoke.run({"RAIN_COLLATERAL_CONTRACT_ID": "contract"})

    assert evidence.allowed_mcc == "7372"
    assert evidence.attack_mcc == "5947"
    assert evidence.approved_raw_json.startswith('{"transactionId":"tx-approved"')
    assert fake.closed is True


async def test_missing_contract_fails_before_composition() -> None:
    with pytest.raises(ValueError, match="COLLATERAL_CONTRACT_ID"):
        await smoke.run({})


@pytest.mark.parametrize(
    ("fake", "message"),
    [
        (ports(approved="declined"), "legitimate authorization"),
        (ports(declined="authorized"), "auto-declined"),
        (ports(reason="wrong"), "auto-declined"),
        (ports(settled="authorized"), "settled as"),
    ],
)
async def test_unexpected_live_outcomes_fail_closed(monkeypatch, fake, message) -> None:
    monkeypatch.setattr(smoke, "build_live_rain", lambda _settings, **_kwargs: fake)

    with pytest.raises(AssertionError, match=message):
        await smoke.run({"RAIN_COLLATERAL_CONTRACT_ID": "contract"})

    assert fake.closed is True


def test_main_renders_json(monkeypatch, capsys) -> None:
    evidence = smoke.LiveEnforcementEvidence(
        "card", "7372", "5947", "fund", "approved", "declined", "settled"
    )

    async def fake_run(_environ):
        return evidence

    monkeypatch.setattr(smoke, "run", fake_run)

    assert smoke.main() == 0
    assert '"allowed_mcc": "7372"' in capsys.readouterr().out
