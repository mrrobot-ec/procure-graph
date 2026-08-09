"""Persistence records: lowercase status vocabularies mirroring the DB CHECKs."""

from procuregraph.application.ports.records import (
    CaseStatus,
    RailOperationStatus,
    RailOperationType,
    ReservationStatus,
    TaskKind,
    TaskStatus,
)


def test_every_status_vocabulary_is_lowercase_and_mirrors_design_02() -> None:
    assert [k.value for k in TaskKind] == ["audition", "purchase", "verification"]
    assert [s.value for s in TaskStatus] == ["pending", "running", "done", "failed"]
    assert [t.value for t in RailOperationType] == [
        "issue_card",
        "freeze_card",
        "retire_card",
        "submit_payment",
        "confirm_settlement",
        "reverse_payment",
        "refund_payment",
        "probe_authorization",
    ]
    assert [s.value for s in RailOperationStatus] == [
        "prepared",
        "in_progress",
        "succeeded",
        "failed",
        "unknown",
    ]
    assert [s.value for s in CaseStatus] == ["open", "resolved"]
    assert [s.value for s in ReservationStatus] == ["reserved", "committed", "released"]
