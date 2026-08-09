"""Consistent machine-readable API error envelope."""

from pydantic import BaseModel, ConfigDict


class ErrorBody(BaseModel):
    """A stable error code and human-readable message."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class ErrorEnvelope(BaseModel):
    """The response shape shared by validation and expected API failures."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorBody
