"""Run admission and control: 202 without waiting, 409 without a second run."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID

import pytest

from procuregraph.application.payment.authorize_and_reserve import ApprovalPayload
from procuregraph.application.ports.mission_control import MissionControlDisposition
from procuregraph.application.ports.mission_queries import MissionReadModel
from procuregraph.application.ports.mission_runner import MissionRunDisposition
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId, PaymentId
from procuregraph.infrastructure.graph.api_adapters import (
    AttackSimulationSwitch,
    GraphMissionControl,
    GraphMissionRunner,
    _run_admission_key,
)
from procuregraph.infrastructure.graph.errors import MissionBusyError

MISSION = MissionId(UUID("00000000-0000-0000-0000-0000000000a1"))
READ_MODEL = MissionReadModel(
    id=MISSION,
    objective="process_support_ticket_batch",
    status=MandateStatus.ACTIVE,
    total_budget_minor=2000,
    minimum_quality_bp=9500,
)
APPROVAL = ApprovalPayload(
    MISSION,
    PaymentId(UUID("00000000-0000-0000-0000-0000000000b1")),
    1,
    "digest",
    "operator@example.com",
    datetime(2026, 8, 4, tzinfo=UTC),
)


class FakeQueries:
    def __init__(self, mission: MissionReadModel | None = READ_MODEL) -> None:
        self.mission = mission

    async def get(self, mission_id: MissionId) -> MissionReadModel | None:
        del mission_id
        return self.mission


class FakeRunner:
    def __init__(self, raises: Exception | None = None) -> None:
        self.raises = raises
        self.started: list[tuple[str, object]] = []
        self.resumed: list[tuple[str, dict[str, object]]] = []
        self.release = asyncio.Event()

    async def start(self, mission_id: str, state: object) -> dict[str, object]:
        self.started.append((mission_id, state))
        await self.release.wait()
        if self.raises is not None:
            raise self.raises
        return {"terminal_reason": None}

    async def resume(self, mission_id: str, resume_value: dict[str, object]) -> dict[str, object]:
        self.resumed.append((mission_id, resume_value))
        if self.raises is not None:
            raise self.raises
        return {}


class FakeAdmissionLocks:
    """Shared durable-lock semantics across otherwise independent API workers."""

    def __init__(self) -> None:
        self.held: set[int] = set()

    @asynccontextmanager
    async def hold(self, key: int) -> AsyncIterator[bool]:
        acquired = key not in self.held
        if acquired:
            self.held.add(key)
        try:
            yield acquired
        finally:
            if acquired:
                self.held.remove(key)


def make_runner(
    runner: FakeRunner,
    queries: FakeQueries | None = None,
    locks: FakeAdmissionLocks | None = None,
) -> tuple[GraphMissionRunner, AttackSimulationSwitch]:
    switch = AttackSimulationSwitch()
    return (
        GraphMissionRunner(runner, queries or FakeQueries(), switch, locks or FakeAdmissionLocks()),
        switch,
    )


async def test_a_run_is_admitted_without_waiting_for_the_graph() -> None:
    fake = FakeRunner()
    adapter, _ = make_runner(fake)

    result = await adapter.run(MISSION)

    assert result.disposition is MissionRunDisposition.ACCEPTED
    assert result.mission == READ_MODEL
    fake.release.set()
    await adapter.aclose()


async def test_task_start_failure_releases_durable_admission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeRunner()
    locks = FakeAdmissionLocks()
    adapter, _ = make_runner(fake, locks=locks)

    def fail_to_start(coroutine: object) -> None:
        coroutine.close()  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
        raise RuntimeError("task start failed")

    monkeypatch.setattr(asyncio, "create_task", fail_to_start)

    with pytest.raises(RuntimeError, match="task start failed"):
        await adapter.run(MISSION)
    assert locks.held == set()


def test_admission_keys_stay_in_postgres_signed_bigint_range() -> None:
    positive = _run_admission_key("00000000-0000-0000-0000-000000000001")
    negative = _run_admission_key("80000000-0000-0000-0000-000000000000")

    assert 0 < positive < 2**63
    assert -(2**63) <= negative < 0


async def test_a_second_run_of_a_live_mission_is_refused() -> None:
    fake = FakeRunner()
    adapter, _ = make_runner(fake)

    first = await adapter.run(MISSION)
    second = await adapter.run(MISSION)

    assert first.disposition is MissionRunDisposition.ACCEPTED
    assert second.disposition is MissionRunDisposition.ALREADY_RUNNING
    fake.release.set()
    await adapter.aclose()


async def test_a_second_api_worker_loses_admission_before_either_returns_202() -> None:
    locks = FakeAdmissionLocks()
    first_graph = FakeRunner()
    second_graph = FakeRunner()
    first, _ = make_runner(first_graph, locks=locks)
    second, _ = make_runner(second_graph, locks=locks)

    accepted = await first.run(MISSION)
    refused = await second.run(MISSION)

    assert accepted.disposition is MissionRunDisposition.ACCEPTED
    assert refused.disposition is MissionRunDisposition.ALREADY_RUNNING
    assert second_graph.started == []
    first_graph.release.set()
    await first.aclose()


async def test_a_finished_run_frees_the_mission_for_another() -> None:
    fake = FakeRunner()
    adapter, _ = make_runner(fake)

    await adapter.run(MISSION)
    fake.release.set()
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    assert (await adapter.run(MISSION)).disposition is MissionRunDisposition.ACCEPTED
    await adapter.aclose()


async def test_an_unknown_mission_is_not_found() -> None:
    adapter, _ = make_runner(FakeRunner(), FakeQueries(mission=None))

    assert (await adapter.run(MISSION)).disposition is MissionRunDisposition.NOT_FOUND


async def test_the_simulation_switch_reaches_the_started_state() -> None:
    fake = FakeRunner()
    adapter, switch = make_runner(fake)
    await switch.set(MISSION, enabled=True)

    await adapter.run(MISSION)
    await asyncio.sleep(0)
    fake.release.set()
    await adapter.aclose()

    assert fake.started[0][1]["attack_simulation"] is True  # type: ignore[index]  # fixture guarantees the asserted mapping shape
    assert fake.started[0][1]["injection_flags"] == [  # type: ignore[index]  # fixture guarantees the asserted mapping shape
        "embedded_payment_instruction"
    ]


async def test_live_buyer_mode_starts_without_the_fixture_injection_flag() -> None:
    fake = FakeRunner()
    switch = AttackSimulationSwitch()
    adapter = GraphMissionRunner(
        fake,
        FakeQueries(),
        switch,
        FakeAdmissionLocks(),
        attack_fixture_flags=(),
    )
    await switch.set(MISSION, enabled=True)

    await adapter.run(MISSION)
    await asyncio.sleep(0)
    fake.release.set()
    await adapter.aclose()

    assert fake.started[0][1]["attack_simulation"] is True  # type: ignore[index]  # fixture guarantees the asserted mapping shape
    assert fake.started[0][1]["injection_flags"] == []  # type: ignore[index]  # fixture guarantees the asserted mapping shape


async def test_the_switch_can_be_turned_back_off() -> None:
    switch = AttackSimulationSwitch()
    await switch.set(MISSION, enabled=True)
    await switch.set(MISSION, enabled=False)

    assert await switch.enabled_for(MISSION) is False


@pytest.mark.parametrize("error", [MissionBusyError("m"), RuntimeError("boom")])
async def test_a_failing_run_is_logged_and_never_escapes_the_task(error: Exception) -> None:
    fake = FakeRunner(raises=error)
    adapter, _ = make_runner(fake)

    await adapter.run(MISSION)
    fake.release.set()
    await adapter.aclose()


async def test_closing_cancels_an_in_flight_run() -> None:
    fake = FakeRunner()
    adapter, _ = make_runner(fake)

    await adapter.run(MISSION)
    await adapter.aclose()

    assert (await adapter.run(MISSION)).disposition is MissionRunDisposition.ACCEPTED
    fake.release.set()
    await adapter.aclose()


async def test_an_approval_resumes_with_the_full_typed_payload() -> None:
    fake = FakeRunner()
    control = GraphMissionControl(fake, FakeQueries(), AttackSimulationSwitch())

    result = await control.approve(MISSION, APPROVAL)

    assert result.disposition is MissionControlDisposition.ACCEPTED
    mission_id, resume = fake.resumed[0]
    assert mission_id == str(MISSION)
    assert resume["decision"] == "approved"
    # A bare "approved" is exactly what the authorize use case refuses.
    assert resume["payload"]["merchant_amount_digest"] == "digest"  # type: ignore[index]  # fixture guarantees the asserted mapping shape


async def test_a_rejection_resumes_with_the_rejected_decision() -> None:
    fake = FakeRunner()
    control = GraphMissionControl(fake, FakeQueries(), AttackSimulationSwitch())

    await control.reject(MISSION, APPROVAL)

    assert fake.resumed[0][1]["decision"] == "rejected"


async def test_a_decision_on_an_unknown_mission_is_not_found() -> None:
    control = GraphMissionControl(FakeRunner(), FakeQueries(mission=None), AttackSimulationSwitch())

    assert (await control.approve(MISSION, APPROVAL)).disposition is (
        MissionControlDisposition.NOT_FOUND
    )


async def test_a_busy_thread_conflicts_rather_than_losing_the_decision() -> None:
    control = GraphMissionControl(
        FakeRunner(raises=MissionBusyError("m")), FakeQueries(), AttackSimulationSwitch()
    )

    assert (await control.approve(MISSION, APPROVAL)).disposition is (
        MissionControlDisposition.CONFLICT
    )


async def test_the_simulation_switch_is_set_through_control() -> None:
    switch = AttackSimulationSwitch()
    control = GraphMissionControl(FakeRunner(), FakeQueries(), switch)

    result = await control.set_attack_simulation(MISSION, enabled=True)

    assert result.disposition is MissionControlDisposition.ACCEPTED
    assert await switch.enabled_for(MISSION) is True


async def test_the_switch_refuses_an_unknown_mission() -> None:
    control = GraphMissionControl(FakeRunner(), FakeQueries(mission=None), AttackSimulationSwitch())

    assert (await control.set_attack_simulation(MISSION, enabled=True)).disposition is (
        MissionControlDisposition.NOT_FOUND
    )


async def test_a_run_that_raises_is_contained_and_reported_as_finished() -> None:
    """A failed graph run must not escape the background task or wedge the mission."""
    fake = FakeRunner(raises=RuntimeError("boom"))
    adapter, _ = make_runner(fake)

    await adapter.run(MISSION)
    fake.release.set()
    for _ in range(6):
        await asyncio.sleep(0)

    # The mission is admittable again: the failure was recorded, not swallowed
    # into a permanently "live" slot.
    assert (await adapter.run(MISSION)).disposition is MissionRunDisposition.ACCEPTED
    await adapter.aclose()


async def test_a_lock_refusal_is_contained_too() -> None:
    fake = FakeRunner(raises=MissionBusyError("m"))
    adapter, _ = make_runner(fake)

    await adapter.run(MISSION)
    fake.release.set()
    for _ in range(6):
        await asyncio.sleep(0)

    assert (await adapter.run(MISSION)).disposition is MissionRunDisposition.ACCEPTED
    await adapter.aclose()
