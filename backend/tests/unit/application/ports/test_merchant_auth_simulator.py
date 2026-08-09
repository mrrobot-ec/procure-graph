"""MerchantAuthSimulatorPort: mock-only merchant authorization."""

from procuregraph.application.ports.merchant_auth_simulator import (
    AuthorizationResult,
    MerchantAuthSimulatorPort,
)
from procuregraph.domain.shared.money import Money
from tests.unit.application.fakes import FakeMerchantSimulator, Stores


async def test_the_fake_satisfies_the_protocol(stores: Stores) -> None:
    port: MerchantAuthSimulatorPort = FakeMerchantSimulator(
        stores,
        AuthorizationResult(approved=False, auth_id=None, declined_reason="merchant_not_allowed"),
    )
    result = await port.simulate_authorization("card-1", "giftcardhub", Money(500, "USD"))
    assert not result.approved
    assert result.declined_reason == "merchant_not_allowed"
    assert stores.call_log == ["merchant.simulate_authorization"]
