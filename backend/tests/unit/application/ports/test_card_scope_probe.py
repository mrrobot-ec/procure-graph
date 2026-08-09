"""CardScopeProbePort stays a narrow, money-free evidence capability."""

from __future__ import annotations

from dataclasses import dataclass, field

from procuregraph.domain.shared.money import Money


@dataclass
class Probe:
    calls: list[tuple[str, Money]] = field(default_factory=list)

    async def probe_scope(self, card_ref: str, amount: Money) -> None:
        self.calls.append((card_ref, amount))


async def test_the_probe_contract_carries_only_card_reference_and_amount() -> None:
    probe = Probe()

    await probe.probe_scope("card-1", Money(1200, "USD"))

    assert probe.calls == [("card-1", Money(1200, "USD"))]
