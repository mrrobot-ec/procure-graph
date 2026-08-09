"""Mission query read-model vocabulary."""

from uuid import UUID

from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId


def test_mission_read_model_uses_domain_status_and_integer_units() -> None:
    model = MissionReadModel(
        MissionId(UUID(int=1)), "objective", MandateStatus.ACTIVE, 2_000, 9_000
    )
    assert model.total_budget_minor == 2_000
    assert model.minimum_quality_bp == 9_000
