"""ProviderDocNormalizerPort: docs in, typed candidates out."""

from procuregraph.application.ports.provider_doc_normalizer import (
    ProviderCandidate,
    ProviderDocNormalizerPort,
)
from procuregraph.domain.payment.rail import Rail
from tests.unit.application.fakes import FakeNormalizer

CANDIDATE = ProviderCandidate(
    provider_id="exactflow",
    merchant_id="exactflow",
    merchant_name="ExactFlow",
    category="ai_services",
    rail=Rail.X402,
    price_minor=1800,
    audition_price_minor=5,
    claimed_quality_bp=9800,
    endpoint_url="https://exactflow.example/run",
)


async def test_the_fake_satisfies_the_protocol() -> None:
    normalizer: ProviderDocNormalizerPort = FakeNormalizer((CANDIDATE,))
    assert await normalizer.normalize(("docs",)) == (CANDIDATE,)
