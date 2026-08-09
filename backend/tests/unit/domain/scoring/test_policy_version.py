"""ScoringPolicyVersion completeness."""

import pytest

from procuregraph.domain.scoring.errors import InvalidScoringPolicyError
from procuregraph.domain.scoring.policy_version import ScoringPolicyVersion


def test_a_complete_policy_version_constructs() -> None:
    policy = ScoringPolicyVersion(version="scoring-v1", content_hash="sha256:abc")
    assert policy.version == "scoring-v1"
    assert policy.content_hash == "sha256:abc"


def test_a_missing_version_is_rejected() -> None:
    with pytest.raises(InvalidScoringPolicyError):
        ScoringPolicyVersion(version="", content_hash="sha256:abc")


def test_a_missing_hash_is_rejected() -> None:
    with pytest.raises(InvalidScoringPolicyError):
        ScoringPolicyVersion(version="scoring-v1", content_hash="")
