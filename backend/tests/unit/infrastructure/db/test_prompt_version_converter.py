from procuregraph.application.ports.records import EvalReport
from procuregraph.infrastructure.db import prompt_version_converter
from tests.unit.infrastructure.db.conftest import prompt


def test_prompt_round_trip_and_report_variants() -> None:
    source = prompt()
    assert (
        prompt_version_converter.to_domain(prompt_version_converter.from_domain(source)) == source
    )
    assert prompt_version_converter.report_to_domain(None) is None
    report = prompt_version_converter.report_to_domain(
        {
            "metrics": {"accuracy": 1.0},
            "determinism_runs": 3,
            "determinism_passes": 3,
        }
    )
    assert report is not None
    assert report.raw == {}
    report_with_raw = prompt_version_converter.report_to_domain(
        {
            "metrics": {},
            "determinism_runs": 1,
            "determinism_passes": 1,
            "raw": {"case": "pass"},
        }
    )
    assert report_with_raw is not None
    assert report_with_raw.raw == {"case": "pass"}
    report_source = EvalReport({"accuracy": 1.0}, 3, 3, {"case": "pass"})
    assert (
        prompt_version_converter.report_to_domain(
            prompt_version_converter.report_from_domain(report_source)
        )
        == report_source
    )
