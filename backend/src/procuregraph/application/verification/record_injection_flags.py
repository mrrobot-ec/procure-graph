"""record_injection_flags: ledger the stage-1 injection flags — and NOTHING else.

The prompt defense working is itself a demo moment (product spec beat 6 stage 1):
the buyer transcribed the injection into flags and produced NO proposal. This use
case appends that fact to the ledger; the attack gate runs strictly after it has
committed, because interrupt nodes re-run on resume (design/01 correction 6).
"""

from __future__ import annotations

from dataclasses import dataclass

from procuregraph.application.ports.unit_of_work import UnitOfWorkFactory
from procuregraph.domain.evidence.envelope import EventDraft
from procuregraph.domain.shared.clock import Clock
from procuregraph.domain.shared.ids import MissionId

_COMMAND_NAMESPACE = "record-injection-flags"


def injection_flags_command_id(mission_id: MissionId) -> str:
    """Stable replay identity for the mission's one stage-one flag command."""
    return f"{_COMMAND_NAMESPACE}:{mission_id}"


@dataclass(frozen=True)
class RecordInjectionFlagsCommand:
    mission_id: MissionId
    flags: tuple[str, ...]
    command_id: str


@dataclass(frozen=True)
class RecordInjectionFlagsResult:
    recorded: bool
    flags: tuple[str, ...]


@dataclass(frozen=True)
class RecordInjectionFlags:
    """Flags are data on the ledger; they never become a proposal."""

    uow: UnitOfWorkFactory
    clock: Clock

    async def execute(self, command: RecordInjectionFlagsCommand) -> RecordInjectionFlagsResult:
        if not command.flags:
            return RecordInjectionFlagsResult(recorded=False, flags=())
        async with self.uow() as uow:
            await uow.ledger_head.append(
                command.mission_id,
                EventDraft(
                    event_type="injection.flagged",
                    occurred_at=self.clock.now(),
                    payload={
                        "flags": list(command.flags),
                        "count": len(command.flags),
                        # Stage one ledgers the flags and refuses to propose;
                        # the claim is only checkable if the row states it.
                        "proposal_created": False,
                    },
                    causation_id=command.command_id,
                ),
            )
            await uow.commit()
        return RecordInjectionFlagsResult(recorded=True, flags=command.flags)
