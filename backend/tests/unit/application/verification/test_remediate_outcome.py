"""remediate_outcome: degrade-or-fail, with the purchase saga structurally unreachable."""

import dataclasses
from uuid import UUID

import pytest

from procuregraph.application.ports.outcome_verifications_repository import (
    OutcomeVerificationRecord,
)
from procuregraph.application.ports.records import TaskStatus
from procuregraph.application.verification.remediate_outcome import (
    RemediateOutcome,
    RemediateOutcomeCommand,
    RemediationDecision,
)
from procuregraph.domain.shared.ids import AttemptId
from tests.unit.application.conftest import MISSION, PURCHASE_TASK
from tests.unit.application.fakes import FixedClock, Stores, uow_factory


def make_handler(stores: Stores) -> RemediateOutcome:
    return RemediateOutcome(uow=uow_factory(stores), clock=FixedClock())


VERIFICATION = UUID(int=0x701)


def command(stores: Stores, quality_bp: int | None) -> RemediateOutcomeCommand:
    stores.outcome_verifications[VERIFICATION] = OutcomeVerificationRecord(
        id=VERIFICATION,
        mission_id=MISSION,
        task_id=PURCHASE_TASK,
        attempt_id=AttemptId(UUID(int=0x702)),
        quality_bp=quality_bp or 0,
        elapsed_ms=100,
        verdict="fail",
    )
    return RemediateOutcomeCommand(
        mission_id=MISSION,
        task_id=PURCHASE_TASK,
        verification_id=VERIFICATION,
    )


@pytest.mark.usefixtures("mission")
async def test_a_near_miss_within_tolerance_is_accepted_degraded(stores: Stores) -> None:
    result = await make_handler(stores).execute(command(stores, 9450))
    assert result.decision is RemediationDecision.ACCEPT_DEGRADED
    assert stores.tasks[PURCHASE_TASK].status is not TaskStatus.FAILED
    assert stores.ledger_types(MISSION) == ["outcome.remediated"]


@pytest.mark.usefixtures("mission")
async def test_a_deep_shortfall_reconciles_failed(stores: Stores) -> None:
    result = await make_handler(stores).execute(command(stores, 9000))
    assert result.decision is RemediationDecision.RECONCILE_FAILED
    assert stores.tasks[PURCHASE_TASK].status is TaskStatus.FAILED


@pytest.mark.usefixtures("mission")
async def test_no_measurement_at_all_reconciles_failed(stores: Stores) -> None:
    result = await make_handler(stores).execute(command(stores, None))
    assert result.decision is RemediationDecision.RECONCILE_FAILED


@pytest.mark.usefixtures("mission")
async def test_remediation_never_calls_purchase_ports(stores: Stores) -> None:
    """Structural + behavioral proof: no rail/card port is even injectable."""
    handler = make_handler(stores)
    field_names = {field.name for field in dataclasses.fields(handler)}
    assert field_names == {"uow", "clock", "tolerance_bp"}
    await handler.execute(command(stores, 9000))
    assert stores.rail_calls() == []


@pytest.mark.usefixtures("mission")
async def test_remediation_requires_persisted_matching_verification(stores: Stores) -> None:
    with pytest.raises(RuntimeError, match="matching persisted verification"):
        await make_handler(stores).execute(
            RemediateOutcomeCommand(MISSION, PURCHASE_TASK, UUID(int=0xDEAD))
        )
