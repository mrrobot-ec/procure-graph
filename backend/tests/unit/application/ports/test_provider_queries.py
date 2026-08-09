"""Provider query read-model vocabulary."""

from procuregraph.application.ports.provider_queries import PricingModel, ProviderReadModel
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import ProviderId


def test_provider_has_no_price_and_pricing_model_is_lowercase() -> None:
    provider = ProviderReadModel(
        ProviderId("exact-flow"), "ExactFlow", Rail.X402, "software", "https://example.test"
    )
    assert provider.id == "exact-flow"
    assert PricingModel.PER_UNIT.value == "per_unit"
