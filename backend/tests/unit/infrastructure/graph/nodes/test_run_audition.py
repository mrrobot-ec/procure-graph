"""run_audition node: typed success/failure results keyed by provider."""

from procuregraph.application.ports.x402_payment import PaymentFailure
from procuregraph.infrastructure.graph.nodes.compile_mandate import make_compile_mandate
from procuregraph.infrastructure.graph.nodes.discover_providers import (
    make_discover_providers,
)
from procuregraph.infrastructure.graph.nodes.run_audition import make_run_audition
from procuregraph.infrastructure.graph.state import AuditionPacket
from tests.unit.infrastructure.graph.conftest import (
    EXACTFLOW_URL,
    GRAPH_MISSION,
    make_harness,
    mission_input,
)


async def packet(harness) -> AuditionPacket:
    await make_compile_mandate(harness.container)(mission_input())
    update = await make_discover_providers(harness.container)(mission_input())
    return AuditionPacket(
        mission_id=GRAPH_MISSION,
        audition_offer_id=update["audition_offer_ids"][0],
    )


async def test_a_measured_audition_lands_in_the_id_map() -> None:
    harness = make_harness()
    sent = await packet(harness)
    update = await make_run_audition(harness.container)(sent)
    assert set(update) == {"audition_ids_by_provider"}
    assert "exactflow" in update["audition_ids_by_provider"]


async def test_a_typed_failure_lands_in_the_failure_map() -> None:
    harness = make_harness()
    sent = await packet(harness)
    harness.x402.outcomes[EXACTFLOW_URL] = PaymentFailure(
        stage="settle", reason="timeout", retryable=True, payment_consumed=True
    )
    update = await make_run_audition(harness.container)(sent)
    assert update == {"failed_audition_provider_ids": ["exactflow"]}
