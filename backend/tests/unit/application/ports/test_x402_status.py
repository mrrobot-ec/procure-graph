"""X402StatusPort: settlement queries never raise for unknown."""

from procuregraph.application.ports.x402_status import (
    SettlementReport,
    SettlementStatus,
    X402StatusPort,
)
from tests.unit.application.fakes import FakeX402Status, Stores


async def test_the_fake_satisfies_the_protocol(stores: Stores) -> None:
    port: X402StatusPort = FakeX402Status(stores)
    report = await port.query_settlement("attempt:p-1")
    assert report.status is SettlementStatus.UNKNOWN
    assert stores.call_log == ["x402.query_settlement"]


def test_statuses_are_lowercase() -> None:
    assert [s.value for s in SettlementStatus] == ["settled", "failed", "unknown"]
    assert SettlementReport(SettlementStatus.SETTLED, "0xa", 1800).amount_minor == 1800
