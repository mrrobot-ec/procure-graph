from uuid import uuid4

from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db.queries.mission_queries import SqlMissionQueries

from .conftest import FakeSession, FakeSessions


def _row(*, compiled=None, quality=8000):
    return {
        "id": uuid4(),
        "status": "active",
        "raw_prompt": "raw objective",
        "compiled": compiled,
        "budget_minor": 1800,
        "quality_target_bp": quality,
        "attack_simulation_enabled": False,
    }


async def test_get_maps_compiled_projection_and_missing_row() -> None:
    missing = SqlMissionQueries(FakeSessions(FakeSession(results=[[]])))
    assert await missing.get(MissionId(uuid4())) is None

    row = _row(compiled={"objective": "compiled objective", "minimum_quality_bp": 9100})
    adapter = SqlMissionQueries(FakeSessions(FakeSession(results=[[row]])))
    model = await adapter.get(MissionId(uuid4()))
    assert model is not None
    assert (model.objective, model.minimum_quality_bp, model.total_budget_minor) == (
        "compiled objective",
        9100,
        1800,
    )
    assert model.attack_simulation_enabled is False


async def test_get_uses_raw_fallback_and_zero_quality() -> None:
    adapter = SqlMissionQueries(FakeSessions(FakeSession(results=[[_row(quality=None)]])))
    model = await adapter.get(MissionId(uuid4()))
    assert model is not None
    assert (model.objective, model.minimum_quality_bp) == ("raw objective", 0)
