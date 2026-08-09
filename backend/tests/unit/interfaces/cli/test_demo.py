"""Demo driver: beat assertions, narration, admission failures, receipt — on fakes."""

import dataclasses
import json
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

import pytest

from procuregraph.application.ports.ledger_queries import (
    LedgerEventPage,
    LedgerEventReadModel,
    LedgerSummaryReadModel,
)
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
    CreateMissionCommand,
    CreateMissionDisposition,
    CreateMissionResult,
)
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.domain.shared.ids import MissionId
from procuregraph.interfaces.cli.demo import (
    DEMO_IDEMPOTENCY_KEY,
    DEMO_NL_REQUEST,
    CardProbe,
    DemoEvidence,
    DemoSurfaces,
    _import_composer,
    collect_events,
    evaluate_beats,
    load_default_surfaces,
    main,
    run_demo,
)
from tests.unit.interfaces.cli.conftest import (
    MISSION,
    START,
    golden_events,
    golden_evidence,
    golden_mission,
    golden_probes,
    golden_summary,
    with_payload,
    without_types,
)


def deviations_by_number(evidence: DemoEvidence) -> dict[int, str | None]:
    return {outcome.beat.number: outcome.deviation for outcome in evaluate_beats(evidence)}


class TestBeatAssertions:
    def test_the_golden_run_holds_every_beat(self) -> None:
        assert all(d is None for d in deviations_by_number(golden_evidence()).values())

    def test_missing_evidence_plan_event_deviates(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "evidence.plan_decided"))
        assert "no evidence.plan_decided" in str(deviations_by_number(evidence)[1])

    def test_a_skip_decision_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "evidence.plan_decided", decision="skip")
        )
        assert "expected 'run_audition'" in str(deviations_by_number(evidence)[1])

    def test_missing_selection_event_deviates_floor_and_winner(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "selection.completed"))
        results = deviations_by_number(evidence)
        assert "no selection.completed" in str(results[2])
        assert "no selection.completed" in str(results[3])

    def test_a_missing_floor_rejection_list_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "selection.completed", floor_rejected="nope")
        )
        assert "no floor_rejected list" in str(deviations_by_number(evidence)[2])

    def test_budgetflow_not_rejected_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "selection.completed", floor_rejected=[])
        )
        assert "was not floor-rejected" in str(deviations_by_number(evidence)[2])

    def test_a_different_winner_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(
                golden_events(), "selection.completed", winner_provider_id="exactflow"
            )
        )
        assert "expected 'legacybatch'" in str(deviations_by_number(evidence)[3])

    def test_a_missing_scope_decline_deviates(self) -> None:
        evidence = golden_evidence(probes=golden_probes()[1:])
        assert "no merchant_not_allowed decline" in str(deviations_by_number(evidence)[4])

    def test_a_decline_after_use_deviates(self) -> None:
        probes = (golden_probes()[1], golden_probes()[0], golden_probes()[2])
        evidence = golden_evidence(probes=probes)
        assert "after use" in str(deviations_by_number(evidence)[4])

    def test_a_missing_1200_settlement_deviates(self) -> None:
        events = tuple(
            item
            for item in golden_events()
            if not (item.event_type == "payment.settled" and item.payload["amount_minor"] == 1200)
        )
        assert "no payment.settled of 1200" in str(
            deviations_by_number(golden_evidence(events=events))[5]
        )

    def test_no_settled_probe_deviates_the_lifecycle_beat(self) -> None:
        evidence = golden_evidence(probes=(golden_probes()[0],))
        assert "no settled card authorization" in str(deviations_by_number(evidence)[6])

    def test_no_card_inactive_after_settle_deviates(self) -> None:
        evidence = golden_evidence(probes=golden_probes()[:2])
        assert "no card_inactive decline" in str(deviations_by_number(evidence)[6])

    def test_live_scoped_declines_satisfy_both_real_rain_beats(self) -> None:
        probes = (
            dataclasses.replace(golden_probes()[0], declined_reason="blocked_mcc"),
            golden_probes()[1],
            dataclasses.replace(
                golden_probes()[2],
                declined_reason="account_credit_limit_exceeded",
            ),
        )
        outcomes = deviations_by_number(golden_evidence(probes=probes))

        assert outcomes[4] is None
        assert outcomes[6] is None

    def test_missing_stage1_flags_deviates(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "injection.flagged"))
        assert "no injection.flagged" in str(deviations_by_number(evidence)[7])

    def test_empty_stage1_flags_deviate(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "injection.flagged", flags=[])
        )
        assert "no flags" in str(deviations_by_number(evidence)[7])

    def test_missing_policy_block_deviates(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "policy.blocked"))
        assert "no policy.blocked" in str(deviations_by_number(evidence)[8])

    def test_a_validation_block_class_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "policy.blocked", block_class="validation")
        )
        assert "expected 'security'" in str(deviations_by_number(evidence)[8])

    def test_missing_reasons_deviate(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "policy.blocked", reasons=["merchant_not_allowed"])
        )
        assert "block reasons" in str(deviations_by_number(evidence)[8])

    def test_an_unrevoked_grant_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "policy.blocked", grant_revoked=False)
        )
        assert "not revoked" in str(deviations_by_number(evidence)[8])

    def test_missing_authority_frozen_deviates(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "agent.frozen"))
        assert "no agent.frozen" in str(deviations_by_number(evidence)[8])

    def test_missing_verification_deviates(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "verification.completed"))
        assert "no verification.completed" in str(deviations_by_number(evidence)[9])

    def test_a_different_quality_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "verification.completed", quality_bp=9200)
        )
        assert "expected 9640" in str(deviations_by_number(evidence)[9])

    def test_missing_reconciliation_event_deviates(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "mission.completed"))
        assert "no mission.completed" in str(deviations_by_number(evidence)[10])

    def test_missing_retirement_order_evidence_deviates(self) -> None:
        evidence = golden_evidence(events=without_types(golden_events(), "credential.retired"))
        assert "beat-order evidence missing" in str(deviations_by_number(evidence)[10])

    def test_verification_before_the_attack_stages_deviates(self) -> None:
        events = tuple(
            dataclasses.replace(item, seq=11)
            if item.event_type == "verification.completed"
            else item
            for item in golden_events()
        )
        assert "locked beat order violated" in str(
            deviations_by_number(golden_evidence(events=events))[10]
        )

    def test_discrepancies_deviate(self) -> None:
        evidence = golden_evidence(
            events=with_payload(
                golden_events(), "mission.completed", discrepancies=["attempt a-1 dangling"]
            )
        )
        assert "reconciliation incomplete" in str(deviations_by_number(evidence)[10])

    def test_a_wrong_spend_total_deviates(self) -> None:
        evidence = golden_evidence(
            events=with_payload(golden_events(), "mission.completed", total_spent_minor=1300)
        )
        assert "!= 1207" in str(deviations_by_number(evidence)[10])

    def test_a_missing_summary_deviates(self) -> None:
        evidence = golden_evidence(with_summary=False)
        assert "no ledger summary" in str(deviations_by_number(evidence)[10])

    def test_a_broken_chain_deviates(self) -> None:
        summary = golden_summary()
        broken = LedgerSummaryReadModel(
            mission_id=summary.mission_id,
            chain_valid=False,
            reconciliation=summary.reconciliation,
            journal=summary.journal,
        )
        evidence = golden_evidence(summary=broken)
        assert "hash chain" in str(deviations_by_number(evidence)[10])

    def test_unresolved_attempts_deviate(self) -> None:
        summary = golden_summary()
        dirty = LedgerSummaryReadModel(
            mission_id=summary.mission_id,
            chain_valid=True,
            reconciliation=type(summary.reconciliation)(
                confirmed_attempts=2, unresolved_attempts=1, mismatched_attempts=0
            ),
            journal=summary.journal,
        )
        assert "unresolved=1" in str(deviations_by_number(golden_evidence(summary=dirty))[10])

    def test_a_journal_mismatch_deviates(self) -> None:
        summary = golden_summary()
        off = LedgerSummaryReadModel(
            mission_id=summary.mission_id,
            chain_valid=True,
            reconciliation=summary.reconciliation,
            journal=type(summary.journal)(
                allocated_minor=2000, reserved_minor=0, committed_minor=1300, released_minor=0
            ),
        )
        assert "journal committed 1300" in str(
            deviations_by_number(golden_evidence(summary=off))[10]
        )


class SteppingClock:
    def __init__(self, step_seconds: float = 1.0, start: datetime = START) -> None:
        self._instant = start
        self._step = step_seconds

    def now(self) -> datetime:
        current = self._instant
        self._instant = self._instant + timedelta(seconds=self._step)
        return current


class FakeCreator:
    def __init__(self, result: CreateMissionResult) -> None:
        self.result = result
        self.commands: list[CreateMissionCommand] = []

    async def execute(self, command: CreateMissionCommand) -> CreateMissionResult:
        self.commands.append(command)
        return self.result


class FakeControl:
    def __init__(self, disposition: MissionControlDisposition) -> None:
        self.disposition = disposition
        self.calls: list[tuple[MissionId, bool]] = []

    async def set_attack_simulation(
        self, mission_id: MissionId, enabled: bool
    ) -> MissionControlResult:
        self.calls.append((mission_id, enabled))
        return MissionControlResult(self.disposition)


class FakeRunner:
    def __init__(self, disposition: MissionRunDisposition) -> None:
        self.disposition = disposition
        self.requested: list[MissionId] = []

    async def run(self, mission_id: MissionId) -> MissionRunResult:
        self.requested.append(mission_id)
        return MissionRunResult(self.disposition)


class FakeMissions:
    """Yields the given read models in order, then repeats the last forever."""

    def __init__(self, sequence: list[MissionReadModel | None]) -> None:
        self.sequence = list(sequence)
        self.requested: list[MissionId] = []

    async def get(self, mission_id: MissionId) -> MissionReadModel | None:
        self.requested.append(mission_id)
        if len(self.sequence) > 1:
            return self.sequence.pop(0)
        return self.sequence[0]


class FakeLedger:
    def __init__(
        self,
        events: tuple[LedgerEventReadModel, ...],
        summary: LedgerSummaryReadModel | None,
        page_size: int = 1000,
    ) -> None:
        self._events = events
        self._summary = summary
        self._page_size = page_size
        self.requested: list[MissionId] = []

    async def events(self, mission_id: MissionId, after_seq: int, limit: int) -> LedgerEventPage:
        self.requested.append(mission_id)
        remaining = [event for event in self._events if event.seq > after_seq]
        page = tuple(remaining[: min(limit, self._page_size)])
        has_more = len(remaining) > len(page) and page
        return LedgerEventPage(events=page, next_seq=page[-1].seq if has_more else None)

    async def summary(self, mission_id: MissionId) -> LedgerSummaryReadModel | None:
        self.requested.append(mission_id)
        return self._summary


class FakeScope:
    def __init__(self, probes: tuple[CardProbe, ...]) -> None:
        self.probes = probes
        self.requested: list[MissionId] = []

    async def scope_probes(self, mission_id: MissionId) -> tuple[CardProbe, ...]:
        self.requested.append(mission_id)
        return self.probes


async def _no_sleep(_: float) -> None:
    return


def surfaces(
    creator: FakeCreator | None = None,
    control: FakeControl | None = None,
    runner: FakeRunner | None = None,
    missions: FakeMissions | None = None,
    ledger: FakeLedger | None = None,
) -> DemoSurfaces:
    created = CreateMissionResult(CreateMissionDisposition.CREATED, golden_mission())
    return DemoSurfaces(
        seed=_seed,
        creator=creator if creator is not None else FakeCreator(created),
        control=control if control is not None else FakeControl(MissionControlDisposition.ACCEPTED),
        runner=runner if runner is not None else FakeRunner(MissionRunDisposition.ACCEPTED),
        missions=missions
        if missions is not None
        else FakeMissions([None, golden_mission(MandateStatus.ACTIVE), golden_mission()]),
        ledger=ledger if ledger is not None else FakeLedger(golden_events(), golden_summary()),
        scope=FakeScope(golden_probes()),
        clock=SteppingClock(),
        sleep=_no_sleep,
    )


async def _seed() -> None:
    return


class TestRunDemo:
    async def test_the_golden_run_narrates_and_exits_zero(self, tmp_path: Path) -> None:
        out = StringIO()
        receipt = tmp_path / "receipt.json"
        stack = surfaces()
        code = await run_demo(stack, out=out, receipt_path=receipt)
        text = out.getvalue()
        assert code == 0
        assert "every beat held" in text
        assert "simulate-compromised-model switch: ON" in text
        assert text.startswith("[10:00:0")
        assert "beat 10" in text
        written = json.loads(receipt.read_text("utf-8"))
        assert written["mission_id"] == str(MISSION)
        assert written["status"] == "completed"
        assert [beat["ok"] for beat in written["beats"]] == [True] * 10

    async def test_the_driver_sends_the_locked_mandate_text(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEMO_IDEMPOTENCY_KEY", raising=False)
        monkeypatch.delenv("DEMO_NL_REQUEST", raising=False)
        created = CreateMissionResult(CreateMissionDisposition.REPLAYED, golden_mission())
        creator = FakeCreator(created)
        await run_demo(surfaces(creator=creator), out=StringIO())
        command = creator.commands[0]
        assert command.nl_request == DEMO_NL_REQUEST
        assert command.idempotency_key == DEMO_IDEMPOTENCY_KEY

    async def test_the_driver_accepts_a_fresh_mission_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DEMO_IDEMPOTENCY_KEY", "demo-live-unique")
        created = CreateMissionResult(CreateMissionDisposition.CREATED, golden_mission())
        creator = FakeCreator(created)
        await run_demo(surfaces(creator=creator), out=StringIO())
        assert creator.commands[0].idempotency_key == "demo-live-unique"

    async def test_the_driver_accepts_an_explicit_mandate_variant(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DEMO_NL_REQUEST", "fully explicit test mandate")
        created = CreateMissionResult(CreateMissionDisposition.CREATED, golden_mission())
        creator = FakeCreator(created)
        await run_demo(surfaces(creator=creator), out=StringIO())
        assert creator.commands[0].nl_request == "fully explicit test mandate"

    async def test_a_refused_create_exits_one(self) -> None:
        creator = FakeCreator(CreateMissionResult(CreateMissionDisposition.INVALID))
        out = StringIO()
        assert await run_demo(surfaces(creator=creator), out=out) == 1
        assert "DEVIATION: mission create" in out.getvalue()

    async def test_a_refused_attack_switch_exits_one(self) -> None:
        control = FakeControl(MissionControlDisposition.NOT_FOUND)
        out = StringIO()
        assert await run_demo(surfaces(control=control), out=out) == 1
        assert "DEVIATION: attack switch" in out.getvalue()

    async def test_a_refused_run_admission_exits_one(self) -> None:
        runner = FakeRunner(MissionRunDisposition.ALREADY_RUNNING)
        out = StringIO()
        assert await run_demo(surfaces(runner=runner), out=out) == 1
        assert "DEVIATION: run admission" in out.getvalue()

    async def test_a_mission_that_never_terminates_times_out(self) -> None:
        missions = FakeMissions([golden_mission(MandateStatus.ACTIVE)])
        out = StringIO()
        stack = DemoSurfaces(
            seed=_seed,
            creator=FakeCreator(
                CreateMissionResult(CreateMissionDisposition.CREATED, golden_mission())
            ),
            control=FakeControl(MissionControlDisposition.ACCEPTED),
            runner=FakeRunner(MissionRunDisposition.ACCEPTED),
            missions=missions,
            ledger=FakeLedger(golden_events(), golden_summary()),
            scope=FakeScope(golden_probes()),
            clock=SteppingClock(step_seconds=60.0),
            sleep=_no_sleep,
        )
        assert await run_demo(stack, timeout_seconds=170.0, out=out) == 1
        assert "no terminal state" in out.getvalue()

    async def test_a_frozen_mission_is_a_deviation(self) -> None:
        missions = FakeMissions([golden_mission(MandateStatus.FROZEN)])
        out = StringIO()
        assert await run_demo(surfaces(missions=missions), out=out) == 1
        assert "mission ended frozen" in out.getvalue()

    async def test_a_beat_deviation_exits_one_and_is_narrated(self) -> None:
        ledger = FakeLedger(
            without_types(golden_events(), "verification.completed"), golden_summary()
        )
        out = StringIO()
        assert await run_demo(surfaces(ledger=ledger), out=out) == 1
        assert "DEVIATION: no verification.completed" in out.getvalue()
        assert "1 deviation(s)" in out.getvalue()


class TestCollectEvents:
    async def test_pagination_reassembles_the_full_ledger(self) -> None:
        ledger = FakeLedger(golden_events(), golden_summary(), page_size=4)
        events = await collect_events(ledger, MISSION)
        assert [item.seq for item in events] == list(range(1, 17))

    async def test_an_empty_ledger_returns_no_events(self) -> None:
        ledger = FakeLedger((), None, page_size=4)
        assert await collect_events(ledger, MISSION) == ()


class TestEntryPoint:
    def test_main_runs_the_demo_and_writes_the_receipt(self, tmp_path: Path) -> None:
        receipt = tmp_path / "receipt.json"
        code = main(
            ["--receipt", str(receipt), "--timeout", "170"],
            load=surfaces,
        )
        assert code == 0
        assert json.loads(receipt.read_text("utf-8"))["mission_id"] == str(MISSION)

    def test_unwired_composition_exits_with_a_clear_message(self) -> None:
        def broken_importer() -> object:
            raise ImportError("no compose_demo_surfaces")

        with pytest.raises(SystemExit, match="not wired"):
            load_default_surfaces(importer=broken_importer)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    def test_a_wired_composer_is_called_for_surfaces(self) -> None:
        stack = surfaces()
        loaded = load_default_surfaces(importer=lambda: lambda: stack)
        assert loaded is stack

    def test_the_default_importer_rejects_an_unwired_composition(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delattr("procuregraph.composition.compose_demo_surfaces", raising=False)
        with pytest.raises(ImportError, match="not defined"):
            _import_composer()

    def test_the_default_importer_returns_a_wired_composer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stack = surfaces()
        monkeypatch.setattr(
            "procuregraph.composition.compose_demo_surfaces",
            lambda: stack,
            raising=False,
        )
        assert _import_composer()() is stack
