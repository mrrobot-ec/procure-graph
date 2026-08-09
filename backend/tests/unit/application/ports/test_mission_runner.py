"""Mission runner result vocabulary."""

from procuregraph.application.ports.mission_runner import (
    MissionRunDisposition,
    MissionRunResult,
)


def test_single_flight_refusal_has_no_mission_response() -> None:
    result = MissionRunResult(MissionRunDisposition.ALREADY_RUNNING)
    assert result.mission is None
