"""Error envelope schema constraints."""

import pytest
from pydantic import ValidationError

from procuregraph.interfaces.api.schemas.errors import ErrorBody, ErrorEnvelope


def test_error_envelope_forbids_unknown_fields() -> None:
    assert ErrorEnvelope(error=ErrorBody(code="x", message="y")).error.code == "x"
    with pytest.raises(ValidationError):
        ErrorEnvelope.model_validate({"error": {"code": "x", "message": "y"}, "extra": 1})
