"""Mission schema unit and approval-shape constraints."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from procuregraph.interfaces.api.schemas.missions import ApprovalRequest, MissionResponse


def test_mission_units_and_typed_approval_validate() -> None:
    mission = MissionResponse(
        id=UUID(int=1),
        objective="objective",
        status="active",
        total_budget_minor=2_000,
        minimum_quality_bp=9_000,
        attack_simulation_enabled=False,
    )
    approval = ApprovalRequest(
        proposal_id=UUID(int=2),
        proposal_version=1,
        merchant_amount_digest="digest",
        approver="operator",
        decided_at=datetime(2026, 8, 8, tzinfo=UTC),
    )
    assert mission.minimum_quality_bp == 9_000
    assert approval.proposal_version == 1


def test_bare_approval_and_invalid_basis_points_are_rejected() -> None:
    with pytest.raises(ValidationError):
        ApprovalRequest.model_validate({"approved": True})
    with pytest.raises(ValidationError):
        MissionResponse(
            id=UUID(int=1),
            objective="objective",
            status="active",
            total_budget_minor=1,
            minimum_quality_bp=10_001,
            attack_simulation_enabled=False,
        )
