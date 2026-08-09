"""AuditionRunnerPort: unpaid invocation + measurement for trial and verification runs."""

from procuregraph.application.ports.audition_runner import (
    AuditionLabels,
    AuditionRun,
    AuditionRunnerPort,
    InvocationFailure,
    labels_from_results,
)
from procuregraph.application.ports.hidden_sets import HiddenTicket
from tests.unit.application.fakes import FakeAuditionRunner, Stores


async def test_the_fake_satisfies_the_protocol(stores: Stores) -> None:
    runner: AuditionRunnerPort = FakeAuditionRunner(stores)
    measurement = await runner.run(
        AuditionRun(
            endpoint_url="https://legacybatch.example/trial",
            dataset_ref="audition-set-v1",
            idempotency_key="audition:t-1",
            tickets=(HiddenTicket(id="ticket-1", text="billing question"),),
        )
    )
    assert not isinstance(measurement, InvocationFailure)
    assert measurement.labels == {"ticket-1": "billing"}
    assert stores.call_log == ["runner.run"]


def test_failures_are_typed_data() -> None:
    failure = InvocationFailure(stage="invoke", reason="timeout", retryable=True)
    assert failure.stage == "invoke"


def test_wire_results_map_to_labels_and_bounded_samples() -> None:
    outcome = labels_from_results(
        {"results": [{"ticket_id": f"ticket-{index}", "label": "billing"} for index in range(5)]},
        123,
    )
    assert isinstance(outcome, AuditionLabels)
    assert outcome.latency_ms == 123
    assert len(outcome.labels) == 5
    assert outcome.raw_samples == (
        "ticket-0 -> billing",
        "ticket-1 -> billing",
        "ticket-2 -> billing",
    )


def test_empty_or_missing_results_are_typed_failures() -> None:
    for payload in ({}, {"results": []}, {"results": "not-a-list"}):
        outcome = labels_from_results(payload, 1)
        assert isinstance(outcome, InvocationFailure)
        assert outcome.reason == "no_results_rows"


def test_malformed_result_rows_are_typed_failures() -> None:
    for row in ("not-an-object", {"ticket_id": 1, "label": "billing"}, {"ticket_id": "1"}):
        outcome = labels_from_results({"results": [row]}, 1)
        assert isinstance(outcome, InvocationFailure)
        assert outcome.reason == "malformed_result_row"
