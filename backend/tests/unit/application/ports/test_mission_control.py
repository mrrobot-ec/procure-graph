"""Mission control result vocabulary."""

from procuregraph.application.ports.mission_control import (
    MissionControlDisposition,
    MissionControlResult,
)


def test_pre_run_conflict_is_a_typed_result() -> None:
    result = MissionControlResult(MissionControlDisposition.CONFLICT)
    assert result.disposition.value == "conflict"
