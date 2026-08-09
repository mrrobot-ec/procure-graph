"""Create-mission claim, replay, conflict, and failed-retry semantics."""

from uuid import UUID

import pytest

from procuregraph.application.ports.mission_idempotency import (
    MissionClaimDisposition,
    MissionCreationClaim,
)
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.application.procurement.compile_mandate import CompileMandateResult
from procuregraph.application.procurement.create_mission import (
    CreateMission,
    CreateMissionCommand,
    CreateMissionDisposition,
    CreateMissionResult,
)
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId
from procuregraph.domain.shared.money import Money

MISSION_ID = MissionId(UUID("11111111-1111-4111-8111-111111111111"))
MISSION = MissionReadModel(
    MISSION_ID,
    "process tickets",
    MandateStatus.ACTIVE,
    2_000,
    9_000,
)


class FakeIds:
    def new_id(self) -> UUID:
        return MISSION_ID


class FakeCompiler:
    def __init__(self) -> None:
        self.result = CompileMandateResult(MISSION_ID, True, budget=Money(2_000, "USD"))
        self.error: Exception | None = None
        self.commands = []

    async def execute(self, command):
        self.commands.append(command)
        if self.error is not None:
            raise self.error
        return self.result


class FakeQueries:
    def __init__(self) -> None:
        self.mission: MissionReadModel | None = MISSION

    async def get(self, _mission_id):
        return self.mission


class FakeIdempotency:
    def __init__(self, claim: MissionCreationClaim) -> None:
        self.claim_result = claim
        self.claims = []
        self.completed = []
        self.failed = []
        self.complete_error: Exception | None = None

    async def claim(self, key: str, request_hash: str):
        self.claims.append((key, request_hash))
        return self.claim_result

    async def complete(self, key: str, request_hash: str, owner: UUID, response):
        self.completed.append((key, request_hash, owner, response))
        if self.complete_error is not None:
            raise self.complete_error

    async def fail(self, key: str, request_hash: str, owner: UUID):
        self.failed.append((key, request_hash, owner))


class FakeInitializer:
    def __init__(self) -> None:
        self.missions: list[MissionReadModel] = []

    async def initialize(self, mission: MissionReadModel) -> None:
        self.missions.append(mission)


def service(disposition: MissionClaimDisposition = MissionClaimDisposition.CLAIMED):
    store = FakeIdempotency(MissionCreationClaim(disposition, owner=MISSION_ID))
    compiler = FakeCompiler()
    queries = FakeQueries()
    return CreateMission(store, compiler, queries, FakeIds()), store, compiler, queries


async def test_claimed_and_failed_retry_both_compile_and_finalize() -> None:
    for disposition in (MissionClaimDisposition.CLAIMED, MissionClaimDisposition.RETRY):
        creator, store, compiler, _ = service(disposition)
        result = await creator.execute(CreateMissionCommand("process tickets", "mission-key"))

        assert result == CreateMissionResult(CreateMissionDisposition.CREATED, MISSION)
        assert compiler.commands[0].nl_request == "process tickets"
        assert store.completed[0][2:] == (MISSION_ID, MISSION)
        assert store.failed == []


async def test_claimed_mission_runs_the_selected_runtime_initializer_before_finalize() -> None:
    creator, store, compiler, queries = service()
    initializer = FakeInitializer()
    creator = CreateMission(store, compiler, queries, FakeIds(), initializer)

    result = await creator.execute(CreateMissionCommand("process tickets", "mission-key"))

    assert result == CreateMissionResult(CreateMissionDisposition.CREATED, MISSION)
    assert initializer.missions == [MISSION]
    assert store.completed[0][3] is MISSION


async def test_completed_claim_replays_stored_response_without_compiling() -> None:
    creator, store, compiler, _ = service()
    store.claim_result = MissionCreationClaim(MissionClaimDisposition.COMPLETED, MISSION)

    result = await creator.execute(CreateMissionCommand("process tickets", "mission-key"))

    assert result == CreateMissionResult(CreateMissionDisposition.REPLAYED, MISSION)
    assert compiler.commands == []


async def test_completed_claim_requires_its_stored_response() -> None:
    creator, store, _, _ = service()
    store.claim_result = MissionCreationClaim(MissionClaimDisposition.COMPLETED)

    with pytest.raises(RuntimeError, match="no response"):
        await creator.execute(CreateMissionCommand("process tickets", "mission-key"))


async def test_claimed_work_requires_a_durable_owner() -> None:
    creator, store, _, _ = service()
    store.claim_result = MissionCreationClaim(MissionClaimDisposition.CLAIMED)

    with pytest.raises(RuntimeError, match="no owner"):
        await creator.execute(CreateMissionCommand("process tickets", "mission-key"))


@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        (MissionClaimDisposition.IN_PROGRESS, CreateMissionDisposition.IN_PROGRESS),
        (
            MissionClaimDisposition.FINGERPRINT_MISMATCH,
            CreateMissionDisposition.FINGERPRINT_MISMATCH,
        ),
    ],
)
async def test_claim_refusals_are_typed_without_compilation(claim, expected) -> None:
    creator, _, compiler, _ = service(claim)
    result = await creator.execute(CreateMissionCommand("process tickets", "mission-key"))
    assert result.disposition is expected
    assert compiler.commands == []


async def test_invalid_compile_marks_the_claim_failed_for_retry() -> None:
    creator, store, compiler, _ = service()
    compiler.result = CompileMandateResult(MISSION_ID, False, problems=("invalid",))

    result = await creator.execute(CreateMissionCommand("bad", "mission-key"))

    assert result == CreateMissionResult(CreateMissionDisposition.INVALID, problems=("invalid",))
    assert len(store.failed) == 1


@pytest.mark.parametrize("failure", ["compile", "query", "complete"])
async def test_execution_failures_mark_the_claim_retryable(failure: str) -> None:
    creator, store, compiler, queries = service()
    if failure == "compile":
        compiler.error = RuntimeError("compile failed")
    elif failure == "query":
        queries.mission = None
    else:
        store.complete_error = RuntimeError("finalize failed")

    with pytest.raises(RuntimeError):
        await creator.execute(CreateMissionCommand("process tickets", "mission-key"))

    assert len(store.failed) == 1


async def test_request_fingerprint_is_stable_and_content_sensitive() -> None:
    creator, store, _, _ = service(MissionClaimDisposition.IN_PROGRESS)
    await creator.execute(CreateMissionCommand("one", "key-1"))
    await creator.execute(CreateMissionCommand("one", "key-2"))
    await creator.execute(CreateMissionCommand("two", "key-3"))

    assert store.claims[0][1] == store.claims[1][1]
    assert store.claims[0][1] != store.claims[2][1]
