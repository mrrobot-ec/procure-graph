"""Demo CLI surfaces: the deterministic driver and the submission manifest."""

from procuregraph.interfaces.cli.demo import (
    BEATS,
    DEMO_IDEMPOTENCY_KEY,
    DEMO_NL_REQUEST,
    Beat,
    BeatOutcome,
    CardProbe,
    DemoEvidence,
    DemoSurfaces,
    collect_events,
    evaluate_beats,
    run_demo,
    write_receipt,
)
from procuregraph.interfaces.cli.verify import (
    ManifestContext,
    RecordingEvidence,
    RowResult,
    evaluate_manifest,
    render_table,
    verify,
)

__all__ = [
    "BEATS",
    "DEMO_IDEMPOTENCY_KEY",
    "DEMO_NL_REQUEST",
    "Beat",
    "BeatOutcome",
    "CardProbe",
    "DemoEvidence",
    "DemoSurfaces",
    "ManifestContext",
    "RecordingEvidence",
    "RowResult",
    "collect_events",
    "evaluate_beats",
    "evaluate_manifest",
    "render_table",
    "run_demo",
    "verify",
    "write_receipt",
]
