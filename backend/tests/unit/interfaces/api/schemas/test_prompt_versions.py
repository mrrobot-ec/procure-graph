"""Prompt report integer count constraints."""

from uuid import UUID

import pytest
from pydantic import ValidationError

from procuregraph.interfaces.api.schemas.prompt_versions import EvalReportResponse


def test_eval_counts_cannot_be_negative() -> None:
    with pytest.raises(ValidationError):
        EvalReportResponse(
            prompt_version_id=UUID(int=1),
            metrics={},
            determinism_runs=-1,
            determinism_passes=0,
            raw={},
        )
