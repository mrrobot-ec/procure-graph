"""Local strict-schema and response validation never trusts the remote API alone."""

import json

import pytest

from procuregraph.infrastructure.llm.errors import SchemaValidationError
from procuregraph.infrastructure.llm.schema_validation import (
    validate_json_instance,
    validate_json_text,
    validate_strict_schema,
)

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "created_at": {"type": "string", "format": "date-time"},
        "name": {"type": "string", "pattern": "^[a-z]+$"},
        "state": {"type": "string", "enum": ["ready", "blocked"]},
        "note": {"type": ["string", "null"]},
        "amount": {"type": "integer", "minimum": 1, "maximum": 10},
        "flags": {
            "type": "array",
            "items": {"type": "string", "enum": ["safe"]},
            "minItems": 1,
            "maxItems": 2,
        },
    },
    "required": ["id", "created_at", "name", "state", "note", "amount", "flags"],
}
VALUE = {
    "id": "11111111-1111-4111-8111-111111111111",
    "created_at": "2026-08-04T12:00:00Z",
    "name": "safe",
    "state": "ready",
    "note": None,
    "amount": 5,
    "flags": ["safe"],
}


def test_valid_strict_schema_and_json_value_are_accepted() -> None:
    validate_strict_schema(SCHEMA)
    validate_json_instance(VALUE, SCHEMA)
    assert validate_json_text(json.dumps(VALUE), SCHEMA) == VALUE


@pytest.mark.parametrize(
    ("schema", "message"),
    [
        ({"type": "array"}, "root schema"),
        (
            {
                "type": "object",
                "additionalProperties": True,
                "properties": {},
                "required": [],
            },
            "additionalProperties",
        ),
        (
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {"x": {"type": "string"}},
                "required": [],
            },
            "required",
        ),
        (
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {"x": {"type": "string", "minLength": 1}},
                "required": ["x"],
            },
            "minLength",
        ),
        (
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {"x": {"type": ["string", "null"], "enum": ["x"]}},
                "required": ["x"],
            },
            "include null",
        ),
        (
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {"x": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
                "required": ["x"],
            },
            "type union",
        ),
        (
            {
                "type": "object",
                "additionalProperties": False,
                "properties": {"url": {"type": "string", "format": "uri"}},
                "required": ["url"],
            },
            "format",
        ),
    ],
)
def test_noncompliant_strict_schemas_are_rejected(schema: dict[str, object], message: str) -> None:
    with pytest.raises(SchemaValidationError, match=message):
        validate_strict_schema(schema)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"state": "unknown"}, "closed enum"),
        ({"name": "NOT-SAFE"}, "does not match"),
        ({"id": "not-a-uuid"}, "invalid uuid"),
        ({"created_at": "not-a-time"}, "invalid date-time"),
        ({"amount": 0}, "below minimum"),
        ({"amount": 11}, "above maximum"),
        ({"flags": []}, "fewer"),
        ({"flags": ["safe", "safe", "safe"]}, "more"),
        ({"flags": ["wrong"]}, "closed enum"),
        ({"note": 7}, r"expected string \| null"),
    ],
)
def test_invalid_nested_values_are_rejected(change: dict[str, object], message: str) -> None:
    with pytest.raises(SchemaValidationError, match=message):
        validate_json_instance({**VALUE, **change}, SCHEMA)


def test_missing_extra_and_invalid_json_are_rejected() -> None:
    missing = dict(VALUE)
    missing.pop("name")
    with pytest.raises(SchemaValidationError, match="missing required"):
        validate_json_instance(missing, SCHEMA)
    with pytest.raises(SchemaValidationError, match="unexpected property"):
        validate_json_instance({**VALUE, "extra": True}, SCHEMA)
    with pytest.raises(SchemaValidationError, match="invalid JSON"):
        validate_json_text("{", SCHEMA)


def test_any_of_accepts_one_branch_and_rejects_no_matching_branch() -> None:
    schema = {"anyOf": [None, {"type": "string"}, {"type": "integer"}]}
    validate_json_instance("ok", schema)
    with pytest.raises(SchemaValidationError, match="did not match anyOf"):
        validate_json_instance(False, schema)


def test_non_nullable_any_of_is_strict_compliant_and_container_edges_are_checked() -> None:
    strict = {
        "type": "object",
        "additionalProperties": False,
        "properties": {"choice": {"anyOf": [{"type": "string"}, {"type": "integer"}]}},
        "required": ["choice"],
    }
    validate_strict_schema(strict)
    with pytest.raises(SchemaValidationError, match="malformed object schema"):
        validate_json_instance({}, {"type": "object"})
    validate_json_instance(
        {"ignored": "value"},
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {"ignored": "not-a-schema"},
            "required": ["ignored"],
        },
    )
    validate_json_instance([], {"type": "array", "items": "not-a-schema"})
