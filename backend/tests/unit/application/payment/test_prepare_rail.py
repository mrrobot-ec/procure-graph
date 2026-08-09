"""prepare_rail: the claim commits before the issuer is called; replay is a no-op."""

import dataclasses

import pytest

from procuregraph.application.payment.prepare_rail import PrepareRailCommand
from procuregraph.application.ports.records import RailOperationStatus, RailOperationType
from procuregraph.domain.payment.credential import CredentialState
from procuregraph.domain.shared.ids import ProviderId
from procuregraph.domain.shared.money import Money
from tests.unit.application.conftest import (
    EXACTFLOW_OFFER,
    LEGACYBATCH_OFFER,
    MISSION,
    SeededMission,
)
from tests.unit.application.fakes import Stores
from tests.unit.application.payment.conftest import (
    PROPOSAL,
    make_harness,
    reserved_proposal,
)


def command() -> PrepareRailCommand:
    return PrepareRailCommand(mission_id=MISSION, proposal_id=PROPOSAL)


class TestClaimThenAct:
    async def test_prepare_requires_a_persisted_authorized_offer(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        stores.proposals[PROPOSAL].offer_id = None
        with pytest.raises(RuntimeError, match="no authorized offer"):
            await harness.prepare.execute(command())

    async def test_prepare_rejects_a_cross_provider_offer_binding(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        stores.offers[LEGACYBATCH_OFFER] = dataclasses.replace(
            stores.offers[LEGACYBATCH_OFFER], provider_id=ProviderId("other-provider")
        )
        with pytest.raises(RuntimeError, match="offer binding is invalid"):
            await harness.prepare.execute(command())

    async def test_the_claim_commits_before_the_issuer_call(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        stores.call_log.clear()
        await harness.prepare.execute(command())
        assert stores.call_log.index("uow.commit") < stores.call_log.index("cards.issue_card")
        (operation,) = [
            op for op in stores.rail_operations if op.operation_type is RailOperationType.ISSUE_CARD
        ]
        assert operation.status is RailOperationStatus.SUCCEEDED
        assert operation.external_ref == f"card:issue:{PROPOSAL}"

    async def test_the_credential_carries_the_minimized_scope(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        result = await harness.prepare.execute(command())
        credential = stores.credentials[PROPOSAL]
        assert result.credential_id == credential.id
        assert credential.scope.merchant_lock == "legacybatch"
        assert credential.scope.limit == Money(1200, "USD")
        assert credential.scope.expires_after_minutes == 20
        assert credential.scope.single_use
        assert credential.state is CredentialState.ACTIVE
        assert "credential.issued" in stores.ledger_types(MISSION)

    async def test_replaying_a_succeeded_issue_returns_the_same_card_without_a_call(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        await reserved_proposal(harness, mission)
        first = await harness.prepare.execute(command())
        stores.call_log.clear()
        second = await harness.prepare.execute(command())
        assert second.replayed
        assert second.card_ref == first.card_ref
        assert second.credential_id == first.credential_id
        assert stores.rail_calls() == []

    async def test_x402_proposals_need_no_credential(
        self, stores: Stores, mission: SeededMission
    ) -> None:
        harness = make_harness(stores)
        mission.add_proposal(PROPOSAL, offer_id=EXACTFLOW_OFFER)
        result = await harness.prepare.execute(command())
        assert result.credential_id is None
        assert result.card_ref is None
        assert stores.rail_calls() == []
