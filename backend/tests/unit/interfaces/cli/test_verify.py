"""Submission-manifest rows: every §5 requirement gains or loses evidence correctly."""

from dataclasses import replace
from datetime import UTC, datetime

from procuregraph.application.ports.ledger_queries import (
    LedgerEventReadModel,
)
from procuregraph.domain.mandate.status import MandateStatus
from procuregraph.infrastructure.graph.attack import attack_proposal_id
from procuregraph.interfaces.cli.verify import (
    SSE_ROUTE,
    ManifestContext,
    RecordingEvidence,
    evaluate_manifest,
    recording_line,
    verify,
)
from tests.unit.interfaces.cli.conftest import (
    MISSION,
    event,
    golden_events,
    golden_mission,
    golden_summary,
    with_payload,
    without_types,
)


def golden_context(
    events: tuple[LedgerEventReadModel, ...] | None = None,
) -> ManifestContext:
    """The fully-evidenced manifest context; tests perturb it with dataclasses.replace."""
    return ManifestContext(
        mission=golden_mission(),
        events=events if events is not None else golden_events(),
        summary=golden_summary(),
        environ={},
        api_routes=(SSE_ROUTE,),
        recording=None,
    )


def results_by_number(ctx: ManifestContext) -> dict[int, object]:
    return {result.number: result for result in evaluate_manifest(ctx)}


class TestGoldenManifest:
    def test_all_seven_rows_pass_and_exit_zero(self) -> None:
        code, table = verify(golden_context())
        assert code == 0
        assert table.count("| PASS |") == 7
        assert "ALL ROWS EVIDENCED" in table
        assert "recording: not supplied (optional)" in table

    def test_row_two_reports_mock_mode_by_default(self) -> None:
        row = results_by_number(golden_context())[2]
        assert row.mode == "MOCK"  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_row_two_reports_live_mode_from_env(self) -> None:
        ctx = replace(golden_context(), environ={"X402_FACILITATOR_MODE": "live"})
        row = results_by_number(ctx)[2]
        assert row.mode == "LIVE"  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam


class TestRowFailures:
    def test_a_missing_mission_fails_row_one(self) -> None:
        row = results_by_number(replace(golden_context(), mission=None))[1]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_an_unfinished_mission_fails_row_one(self) -> None:
        row = results_by_number(
            replace(golden_context(), mission=golden_mission(MandateStatus.ACTIVE))
        )[1]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_fewer_than_two_providers_fails_row_two(self) -> None:
        events = tuple(
            item
            for item in golden_events()
            if not (
                item.event_type == "audition.completed"
                and item.payload["provider_id"] == "budgetflow"
            )
        )
        row = results_by_number(golden_context(events))[2]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_an_x402_audition_without_a_tx_hash_fails_row_two(self) -> None:
        events = tuple(
            event(
                item.seq,
                "audition.completed",
                {**dict(item.payload), "tx_hash": ""},
            )
            if item.event_type == "audition.completed"
            else item
            for item in golden_events()
        )
        row = results_by_number(golden_context(events))[2]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_missing_selection_event_fails_row_three(self) -> None:
        row = results_by_number(
            golden_context(without_types(golden_events(), "selection.completed"))
        )[3]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_an_empty_ranking_fails_row_three(self) -> None:
        events = with_payload(golden_events(), "selection.completed", ranked=[])
        row = results_by_number(golden_context(events))[3]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_missing_credential_fails_row_four(self) -> None:
        row = results_by_number(
            golden_context(without_types(golden_events(), "credential.issued"))
        )[4]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_wrong_merchant_lock_fails_row_four(self) -> None:
        events = with_payload(golden_events(), "credential.issued", merchant_lock="giftcardhub")
        row = results_by_number(golden_context(events))[4]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_missing_block_fails_row_five(self) -> None:
        row = results_by_number(golden_context(without_types(golden_events(), "policy.blocked")))[5]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_rail_event_for_the_attack_proposal_fails_row_five(self) -> None:
        leak = LedgerEventReadModel(
            mission_id=MISSION,
            seq=16,
            event_type="payment.submitted",
            schema_version=1,
            occurred_at=datetime(2026, 8, 8, 10, 5, 0, tzinfo=UTC),
            payload={"attempt_id": "a-x"},
            event_hash="ff" * 32,
            previous_hash="0f" * 32,
            payment_id=attack_proposal_id(str(MISSION)),
        )
        row = results_by_number(golden_context((*golden_events(), leak)))[5]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam
        assert any("attack proposal: 1" in line for line in row.evidence)  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_wrong_reasons_fail_row_five(self) -> None:
        events = with_payload(golden_events(), "policy.blocked", reasons=["over_envelope"])
        row = results_by_number(golden_context(events))[5]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_wrong_quality_fails_row_six(self) -> None:
        events = with_payload(golden_events(), "verification.completed", quality_bp=9000)
        row = results_by_number(golden_context(events))[6]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_missing_summary_fails_row_six(self) -> None:
        row = results_by_number(replace(golden_context(), summary=None))[6]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_a_missing_sse_route_fails_row_seven(self) -> None:
        row = results_by_number(replace(golden_context(), api_routes=()))[7]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_an_empty_ledger_fails_row_seven(self) -> None:
        row = results_by_number(golden_context(events=()))[7]
        assert not row.passed  # type: ignore[attr-defined]  # test uses a deliberate dynamic probe seam

    def test_any_failed_row_exits_nonzero_with_its_number(self) -> None:
        code, table = verify(replace(golden_context(), api_routes=()))
        assert code == 1
        assert "MISSING EVIDENCE: rows [7]" in table


class TestRecordingEvidence:
    def test_a_present_recording_is_reported_with_its_timestamp(self) -> None:
        recording = RecordingEvidence(
            path="demo.mp4",
            exists=True,
            modified_at=datetime(2026, 8, 8, 9, 0, 0, tzinfo=UTC),
        )
        line, blocks = recording_line(recording)
        assert "demo.mp4" in line
        assert "2026-08-08" in line
        assert not blocks

    def test_a_recording_without_a_timestamp_reads_unknown(self) -> None:
        recording = RecordingEvidence(path="demo.mp4", exists=True, modified_at=None)
        line, blocks = recording_line(recording)
        assert "unknown" in line
        assert not blocks

    def test_a_missing_recording_blocks_the_manifest(self) -> None:
        recording = RecordingEvidence(path="demo.mp4", exists=False, modified_at=None)
        code, table = verify(replace(golden_context(), recording=recording))
        assert code == 1
        assert "recording: MISSING" in table
