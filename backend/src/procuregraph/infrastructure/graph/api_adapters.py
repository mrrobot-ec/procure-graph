"""The HTTP-facing side of the mission graph: run admission and control.

`POST /missions/{id}/run` must answer 202 immediately — a mission takes minutes,
so the request cannot wait for the graph. Admission is therefore two-layered:

* an in-process task registry refuses a second run of the SAME mission in THIS
  worker synchronously, which is what turns into the 409 the API contract
  promises; and
* the PostgreSQL advisory lock inside `SingleFlight` refuses it ACROSS workers,
  where an in-process check is worthless.

Both layers are real. The registry alone would not survive two API replicas; the
advisory lock alone could not answer 409 before the background task starts.

`interfaces` never touches these types directly — it sees only the application
ports, so the graph package stays behind its import contract.
"""

from __future__ import annotations

import asyncio
from contextlib import AbstractAsyncContextManager
from typing import TYPE_CHECKING, Final, Protocol

import structlog

from procuregraph.application.ports.mission_control import (
    MissionControlDisposition,
    MissionControlResult,
)
from procuregraph.application.ports.mission_runner import (
    MissionRunDisposition,
    MissionRunResult,
)
from procuregraph.infrastructure.graph.errors import MissionBusyError
from procuregraph.infrastructure.graph.single_flight import MissionLockPort, advisory_lock_key
from procuregraph.infrastructure.graph.state import initial_mission_state

if TYPE_CHECKING:
    from procuregraph.application.graph_contract import MissionId
    from procuregraph.application.payment.authorize_and_reserve import ApprovalPayload
    from procuregraph.application.ports.mission_queries import (
        MissionQueriesPort,
        MissionReadModel,
    )
    from procuregraph.infrastructure.graph.runner import MissionRunner

_logger = structlog.get_logger()
_UNSIGNED_64: Final = 2**64
_SIGNED_64: Final = 2**63
_RUN_ADMISSION_NAMESPACE: Final = 0x52554E5F41444D49  # "RUN_ADMI"


class _Runner(Protocol):
    """The two entry points a mission's thread may be driven through."""

    async def start(self, mission_id: str, state: object) -> dict[str, object]: ...

    async def resume(
        self, mission_id: str, resume_value: dict[str, object]
    ) -> dict[str, object]: ...


class AttackSimulationPort(Protocol):
    """Persist and read the labelled pre-run attack-simulation flag."""

    async def set(self, mission_id: MissionId, enabled: bool) -> None: ...

    async def enabled_for(self, mission_id: MissionId) -> bool: ...


class AttackSimulationSwitch:
    """In-memory test adapter; production binds the SQL implementation."""

    def __init__(self) -> None:
        self._enabled: set[str] = set()

    async def set(self, mission_id: MissionId, enabled: bool) -> None:
        if enabled:
            self._enabled.add(str(mission_id))
            return
        self._enabled.discard(str(mission_id))

    async def enabled_for(self, mission_id: MissionId) -> bool:
        return str(mission_id) in self._enabled


class GraphMissionRunner:
    """MissionRunnerPort: admit at most one live run per mission, then return."""

    def __init__(
        self,
        runner: MissionRunner | _Runner,
        queries: MissionQueriesPort,
        attack: AttackSimulationPort,
        admission: MissionLockPort,
        attack_fixture_flags: tuple[str, ...] = ("embedded_payment_instruction",),
    ) -> None:
        self._runner = runner
        self._queries = queries
        self._attack = attack
        self._admission = admission
        self._attack_fixture_flags = attack_fixture_flags
        self._runs: dict[str, asyncio.Task[dict[str, object]]] = {}

    async def run(self, mission_id: MissionId) -> MissionRunResult:
        """Accept the run and start it in the background, or refuse with a reason."""
        mission = await self._queries.get(mission_id)
        if mission is None:
            return MissionRunResult(MissionRunDisposition.NOT_FOUND)
        if self._is_live(str(mission_id)):
            return MissionRunResult(MissionRunDisposition.ALREADY_RUNNING)
        guard = self._admission.hold(_run_admission_key(str(mission_id)))
        acquired = await guard.__aenter__()
        if not acquired:
            await guard.__aexit__(None, None, None)
            return MissionRunResult(MissionRunDisposition.ALREADY_RUNNING)
        try:
            started = asyncio.Event()
            self._runs[str(mission_id)] = asyncio.create_task(
                self._execute(mission, guard, started)
            )
            # Transfer lock ownership into a coroutine that has entered its
            # finally block before the request returns 202.  Otherwise an
            # immediate shutdown could cancel an unstarted task and leak the
            # admission connection until process exit.
            await started.wait()
        except BaseException:
            await guard.__aexit__(None, None, None)
            raise
        return MissionRunResult(MissionRunDisposition.ACCEPTED, mission)

    async def aclose(self) -> None:
        """Cancel every in-flight run; the checkpointer holds the durable state."""
        for task in list(self._runs.values()):
            task.cancel()
        if self._runs:
            await asyncio.gather(*self._runs.values(), return_exceptions=True)
        self._runs.clear()

    def _is_live(self, mission_id: str) -> bool:
        task = self._runs.get(mission_id)
        if task is None:
            return False
        if task.done():
            del self._runs[mission_id]
            return False
        return True

    async def _execute(
        self,
        mission: MissionReadModel,
        admission: AbstractAsyncContextManager[bool],
        started: asyncio.Event,
    ) -> dict[str, object]:
        mission_id = str(mission.id)
        # The mandate already exists (creation compiled it), so compile_mandate
        # replays and never re-transcribes: the objective is a label here, not a
        # request the model is asked to interpret again.
        started.set()
        try:
            attack_enabled = await self._attack.enabled_for(mission.id)
            state = initial_mission_state(
                mission_id,
                attack_simulation=attack_enabled,
                injection_flags=self._attack_fixture_flags if attack_enabled else (),
            )
            try:
                return await self._runner.start(mission_id, state)
            except MissionBusyError:
                _logger.warning("mission.run_refused_by_lock", mission_id=mission_id)
                return {}
            except asyncio.CancelledError:
                raise
            except Exception as error:
                _logger.exception(
                    "mission.run_failed", mission_id=mission_id, error_type=type(error).__name__
                )
                return {}
        finally:
            await admission.__aexit__(None, None, None)


class GraphMissionControl:
    """MissionControlPort: typed decisions resumed onto the interrupted thread."""

    def __init__(
        self,
        runner: MissionRunner | _Runner,
        queries: MissionQueriesPort,
        attack: AttackSimulationPort,
    ) -> None:
        self._runner = runner
        self._queries = queries
        self._attack = attack

    async def approve(
        self, mission_id: MissionId, payload: ApprovalPayload
    ) -> MissionControlResult:
        """Resume the escalation with the FULL typed payload, never a bare yes."""
        return await self._decide(mission_id, "approved", payload)

    async def reject(self, mission_id: MissionId, payload: ApprovalPayload) -> MissionControlResult:
        return await self._decide(mission_id, "rejected", payload)

    async def set_attack_simulation(
        self, mission_id: MissionId, enabled: bool
    ) -> MissionControlResult:
        """Set the labelled switch; refuse once the mission is no longer pre-run."""
        mission = await self._queries.get(mission_id)
        if mission is None:
            return MissionControlResult(MissionControlDisposition.NOT_FOUND)
        await self._attack.set(mission_id, enabled)
        return MissionControlResult(MissionControlDisposition.ACCEPTED)

    async def _decide(
        self, mission_id: MissionId, decision: str, payload: ApprovalPayload
    ) -> MissionControlResult:
        if await self._queries.get(mission_id) is None:
            return MissionControlResult(MissionControlDisposition.NOT_FOUND)
        resume_value: dict[str, object] = {
            "decision": decision,
            "payload": {
                "mission_id": str(payload.mission_id),
                "proposal_id": str(payload.proposal_id),
                "proposal_version": payload.proposal_version,
                "merchant_amount_digest": payload.merchant_amount_digest,
                "approver": payload.approver,
                "decided_at": payload.decided_at.isoformat(),
            },
        }
        try:
            await self._runner.resume(str(mission_id), resume_value)
        except MissionBusyError:
            return MissionControlResult(MissionControlDisposition.CONFLICT)
        return MissionControlResult(MissionControlDisposition.ACCEPTED)


def _run_admission_key(mission_id: str) -> int:
    """Put request-path admission in a namespace distinct from graph invoke locks."""
    unsigned = (advisory_lock_key(mission_id) & (_UNSIGNED_64 - 1)) ^ _RUN_ADMISSION_NAMESPACE
    return unsigned - _UNSIGNED_64 if unsigned >= _SIGNED_64 else unsigned


__all__ = [
    "AttackSimulationPort",
    "AttackSimulationSwitch",
    "GraphMissionControl",
    "GraphMissionRunner",
    "_run_admission_key",
]
