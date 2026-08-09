"""Mission HTTP translation, idempotency, control, and validation behavior."""

from datetime import UTC, datetime
from uuid import UUID

import pytest

from procuregraph.application.ports.mission_control import (
    MissionControlDisposition,
    MissionControlResult,
)
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.application.ports.mission_runner import (
    MissionRunDisposition,
    MissionRunResult,
)
from procuregraph.application.procurement.create_mission import (
    CreateMissionDisposition,
    CreateMissionResult,
)
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId
from procuregraph.interfaces.api.routers.missions import router

from .conftest import client_for

MISSION = UUID("11111111-1111-4111-8111-111111111111")
PROPOSAL = UUID("22222222-2222-4222-8222-222222222222")
READ_MODEL = MissionReadModel(
    MissionId(MISSION),
    "process tickets",
    MandateStatus.ACTIVE,
    2_000,
    9_000,
)


class FakeCreator:
    def __init__(self) -> None:
        self.requests: dict[str, tuple[str, MissionReadModel]] = {}
        self.force: CreateMissionDisposition | None = None
        self.missing_success_response = False

    async def execute(self, command):
        if self.force is not None:
            if self.force is CreateMissionDisposition.INVALID:
                return CreateMissionResult(self.force, problems=("bad mandate",))
            return CreateMissionResult(self.force)
        previous = self.requests.get(command.idempotency_key)
        if previous is not None and previous[0] != command.nl_request:
            return CreateMissionResult(CreateMissionDisposition.FINGERPRINT_MISMATCH)
        if previous is not None:
            return CreateMissionResult(CreateMissionDisposition.REPLAYED, previous[1])
        self.requests[command.idempotency_key] = (command.nl_request, READ_MODEL)
        response = None if self.missing_success_response else READ_MODEL
        return CreateMissionResult(CreateMissionDisposition.CREATED, response)


class FakeQueries:
    def __init__(self) -> None:
        self.mission: MissionReadModel | None = READ_MODEL

    async def get(self, _mission_id):
        return self.mission


class FakeRunner:
    def __init__(self) -> None:
        self.result = MissionRunResult(MissionRunDisposition.ACCEPTED, READ_MODEL)
        self.missions = []

    async def run(self, mission_id):
        self.missions.append(mission_id)
        return self.result


class FakeControl:
    def __init__(self) -> None:
        self.result = MissionControlResult(MissionControlDisposition.ACCEPTED)
        self.approvals = []
        self.rejections = []
        self.simulations = []

    async def approve(self, mission_id, payload):
        self.approvals.append((mission_id, payload))
        return self.result

    async def reject(self, mission_id, payload):
        self.rejections.append((mission_id, payload))
        return self.result

    async def set_attack_simulation(self, mission_id, enabled: bool):
        self.simulations.append((mission_id, enabled))
        return self.result


def services():
    return FakeCreator(), FakeQueries(), FakeRunner(), FakeControl()


async def test_create_replays_verbatim_and_rejects_key_fingerprint_change() -> None:
    creator, queries, runner, control = services()
    client = client_for(
        router,
        mission_creator=creator,
        mission_queries=queries,
        mission_runner=runner,
        mission_control=control,
    )
    headers = {"Idempotency-Key": "mission-key"}
    async with client:
        first = await client.post(
            "/missions", json={"nl_request": "process tickets"}, headers=headers
        )
        replay = await client.post(
            "/missions", json={"nl_request": "process tickets"}, headers=headers
        )
        conflict = await client.post("/missions", json={"nl_request": "changed"}, headers=headers)

    assert first.status_code == replay.status_code == 201
    assert first.content == replay.content
    assert first.json()["total_budget_minor"] == 2_000
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_fingerprint_mismatch"


@pytest.mark.parametrize(
    ("disposition", "status", "code"),
    [
        (CreateMissionDisposition.IN_PROGRESS, 409, "idempotency_in_progress"),
        (CreateMissionDisposition.INVALID, 422, "invalid_mission"),
    ],
)
async def test_create_expected_refusals_share_the_error_envelope(disposition, status, code) -> None:
    creator, queries, runner, control = services()
    creator.force = disposition
    client = client_for(
        router,
        mission_creator=creator,
        mission_queries=queries,
        mission_runner=runner,
        mission_control=control,
    )
    async with client:
        response = await client.post(
            "/missions",
            json={"nl_request": "process tickets"},
            headers={"Idempotency-Key": "mission-key"},
        )
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


async def test_create_requires_header_and_success_response() -> None:
    creator, queries, runner, control = services()
    client = client_for(
        router,
        mission_creator=creator,
        mission_queries=queries,
        mission_runner=runner,
        mission_control=control,
    )
    async with client:
        missing_header = await client.post("/missions", json={"nl_request": "x"})
    assert missing_header.status_code == 422
    assert missing_header.json()["error"]["code"] == "validation_error"

    creator.missing_success_response = True
    failing_client = client_for(router, mission_creator=creator)
    with pytest.raises(RuntimeError, match="no response"):
        async with failing_client:
            await failing_client.post(
                "/missions",
                json={"nl_request": "new"},
                headers={"Idempotency-Key": "new-key"},
            )


@pytest.mark.parametrize(
    ("disposition", "status"),
    [
        (MissionRunDisposition.ACCEPTED, 202),
        (MissionRunDisposition.ALREADY_RUNNING, 409),
        (MissionRunDisposition.NOT_FOUND, 404),
    ],
)
async def test_run_maps_single_flight_results(disposition, status) -> None:
    runner = FakeRunner()
    runner.result = MissionRunResult(
        disposition, READ_MODEL if disposition is MissionRunDisposition.ACCEPTED else None
    )
    client = client_for(router, mission_runner=runner)
    async with client:
        response = await client.post(f"/missions/{MISSION}/run")
    assert response.status_code == status


async def test_accepted_run_requires_a_mission_response() -> None:
    runner = FakeRunner()
    runner.result = MissionRunResult(MissionRunDisposition.ACCEPTED)
    client = client_for(router, mission_runner=runner)
    with pytest.raises(RuntimeError, match="no response"):
        async with client:
            await client.post(f"/missions/{MISSION}/run")


async def test_get_mission_and_missing_mission() -> None:
    queries = FakeQueries()
    client = client_for(router, mission_queries=queries)
    async with client:
        found = await client.get(f"/missions/{MISSION}")
        queries.mission = None
        missing = await client.get(f"/missions/{MISSION}")
    assert found.json()["status"] == "active"
    assert missing.status_code == 404


def decision_body():
    return {
        "proposal_id": str(PROPOSAL),
        "proposal_version": 2,
        "merchant_amount_digest": "digest",
        "approver": "demo-operator",
        "decided_at": datetime(2026, 8, 8, tzinfo=UTC).isoformat(),
    }


async def test_approval_rejection_and_attack_switch_are_typed_passthroughs() -> None:
    control = FakeControl()
    client = client_for(router, mission_control=control)
    async with client:
        approved = await client.post(f"/missions/{MISSION}/approve", json=decision_body())
        rejected = await client.post(f"/missions/{MISSION}/reject", json=decision_body())
        switched = await client.post(
            f"/missions/{MISSION}/attack-simulation", json={"enabled": True}
        )
    assert approved.json()["decision"] == "approved"
    assert rejected.json()["decision"] == "rejected"
    assert switched.json()["enabled"] is True
    assert control.approvals[0][1].proposal_id == PROPOSAL
    assert control.rejections[0][1].approver == "demo-operator"
    assert control.simulations == [(MISSION, True)]


async def test_bare_approved_is_422_and_control_refusals_are_consistent() -> None:
    control = FakeControl()
    client = client_for(router, mission_control=control)
    async with client:
        bare = await client.post(f"/missions/{MISSION}/approve", json={"approved": True})
        control.result = MissionControlResult(MissionControlDisposition.NOT_FOUND)
        missing = await client.post(f"/missions/{MISSION}/reject", json=decision_body())
        control.result = MissionControlResult(MissionControlDisposition.CONFLICT)
        conflict = await client.post(
            f"/missions/{MISSION}/attack-simulation", json={"enabled": False}
        )
    assert bare.status_code == 422
    assert bare.json()["error"]["code"] == "validation_error"
    assert missing.status_code == 404
    assert conflict.status_code == 409


async def test_missing_composition_service_is_503() -> None:
    client = client_for(router)
    async with client:
        response = await client.get(f"/missions/{MISSION}")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
