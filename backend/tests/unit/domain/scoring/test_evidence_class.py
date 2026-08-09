"""EvidenceClass: canonical vocabulary in confidence-penalty order."""

from procuregraph.domain.scoring.evidence_class import EvidenceClass


def test_the_vocabulary_is_canonical_and_ordered_by_growing_penalty() -> None:
    assert [e.value for e in EvidenceClass] == [
        "measured_production",
        "measured_trial",
        "provider_claim",
    ]
