"""card_reference: the issuer's card ref is resolved from the issue rail operation."""

from procuregraph.application.payment.card_reference import issue_key, issuer_card_ref
from procuregraph.domain.payment.rail import Rail
from tests.unit.application.conftest import SeededMission
from tests.unit.application.fakes import uow_factory
from tests.unit.application.payment.conftest import PROPOSAL, executing_rain_payment, make_harness


def test_the_issue_key_is_derived_from_the_proposal():
    assert issue_key(PROPOSAL) == f"issue:{PROPOSAL}"


async def test_it_resolves_the_issuer_reference_after_issuance(mission: SeededMission):
    harness = make_harness(mission.stores)
    await executing_rain_payment(harness, mission)

    async with uow_factory(mission.stores)() as uow:
        assert await issuer_card_ref(uow, Rail.RAIN_CARD, PROPOSAL) == f"card:issue:{PROPOSAL}"


async def test_it_resolves_to_none_without_an_issue_operation(mission: SeededMission):
    async with uow_factory(mission.stores)() as uow:
        assert await issuer_card_ref(uow, Rail.RAIN_CARD, PROPOSAL) is None
