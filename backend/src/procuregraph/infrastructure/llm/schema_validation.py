"""Small strict-schema validator for the checked-in LLM contracts.

OpenAI validates structured-output schemas remotely, but ProcureGraph also
validates both the schema shape and every response locally.  Keeping the
supported subset here avoids treating a successful HTTP response as proof that
the payload is safe to feed into deterministic policy code.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import cast
from uuid import UUID

from procuregraph.infrastructure.llm.errors import SchemaValidationError

_ALLOWED_FORMATS = {
    "date-time",
    "time",
    "date",
    "duration",
    "email",
    "hostname",
    "ipv4",
    "ipv6",
    "uuid",
}
_UNSUPPORTED_STRICT_KEYWORDS = {
    "allOf",
    "contains",
    "dependentRequired",
    "if",
    "maxContains",
    "maxLength",
    "maxProperties",
    "minContains",
    "minLength",
    "minProperties",
    "not",
    "patternProperties",
    "propertyNames",
    "then",
    "unevaluatedProperties",
    "uniqueItems",
}


def validate_strict_schema(schema: Mapping[str, object]) -> None:
    """Reject schemas outside ProcureGraph's strict structured-output subset."""
    if schema.get("type") != "object":
        raise SchemaValidationError("$: the root schema must have type object")
    _validate_schema_node(schema, path="$")


def _validate_schema_node(node: object, *, path: str) -> None:
    if isinstance(node, list):
        for index, child in enumerate(node):
            _validate_schema_node(child, path=f"{path}[{index}]")
        return
    if not isinstance(node, Mapping):
        return

    _validate_supported_keywords(node, path=path)

    if "type" not in node and "anyOf" not in node:
        _validate_schema_children(node, path=path)
        return

    any_of = node.get("anyOf")
    if isinstance(any_of, list):
        if any(isinstance(branch, Mapping) and branch.get("type") == "null" for branch in any_of):
            raise SchemaValidationError(f"{path}: nullable fields must use a type union, not anyOf")
        _validate_schema_children(node, path=path)
        return

    schema_type = node.get("type")
    types = _schema_types(schema_type, path=path)
    _validate_nullable_shape(node, schema_type, types, path=path)
    _validate_object_shape(node, types, path=path)
    _validate_schema_format(node, path=path)
    _validate_schema_children(node, path=path)


def _validate_supported_keywords(node: Mapping[object, object], *, path: str) -> None:
    unsupported = sorted(_UNSUPPORTED_STRICT_KEYWORDS & node.keys())
    if unsupported:
        raise SchemaValidationError(f"{path}: unsupported strict keyword {unsupported[0]!r}")


def _validate_nullable_shape(
    node: Mapping[object, object],
    schema_type: object,
    types: tuple[str, ...],
    *,
    path: str,
) -> None:
    if "null" in types and not isinstance(schema_type, list):
        raise SchemaValidationError(f"{path}: nullable fields must use a type union")
    if "null" in types and "enum" in node:
        enum = node["enum"]
        if not isinstance(enum, list) or None not in enum:
            raise SchemaValidationError(f"{path}: a nullable enum must include null")


def _validate_object_shape(
    node: Mapping[object, object], types: tuple[str, ...], *, path: str
) -> None:
    if "object" in types:
        properties = node.get("properties")
        required = node.get("required")
        if node.get("additionalProperties") is not False:
            raise SchemaValidationError(
                f"{path}: object schemas require additionalProperties false"
            )
        if not isinstance(properties, Mapping):
            raise SchemaValidationError(f"{path}: object schemas require properties")
        if not isinstance(required, list) or set(required) != set(properties):
            raise SchemaValidationError(f"{path}: required must list every property exactly once")


def _validate_schema_format(node: Mapping[object, object], *, path: str) -> None:
    schema_format = node.get("format")
    if schema_format is not None and schema_format not in _ALLOWED_FORMATS:
        raise SchemaValidationError(f"{path}: unsupported strict format {schema_format!r}")


def _validate_schema_children(node: Mapping[object, object], *, path: str) -> None:
    for key, child in node.items():
        _validate_schema_node(child, path=f"{path}.{key}")


def validate_json_instance(value: object, schema: Mapping[str, object]) -> None:
    """Validate one decoded value against the supported schema subset."""
    _validate_instance(value, schema, path="$")


def validate_json_text(content: str, schema: Mapping[str, object]) -> object:
    """Decode and validate one JSON response, returning its decoded value."""
    try:
        value: object = json.loads(content)
    except json.JSONDecodeError as error:
        raise SchemaValidationError(f"$: invalid JSON: {error.msg}") from error
    validate_json_instance(value, schema)
    return value


def _validate_instance(value: object, schema: Mapping[str, object], *, path: str) -> None:
    any_of = schema.get("anyOf")
    if isinstance(any_of, list):
        _validate_any_of(value, any_of, path=path)
        return

    _validate_enum(value, schema, path=path)

    types = _schema_types(schema.get("type"), path=path)
    if not _matches_any_type(value, types):
        raise SchemaValidationError(
            f"{path}: expected {' | '.join(types)}, got {type(value).__name__}"
        )
    if value is None:
        return

    if isinstance(value, Mapping) and "object" in types:
        _validate_object_instance(value, schema, path=path)

    if isinstance(value, Sequence) and not isinstance(value, str | bytes) and "array" in types:
        _validate_array_instance(value, schema, path=path)

    if isinstance(value, str) and "string" in types:
        _validate_string_instance(value, schema, path=path)

    if isinstance(value, int | float) and not isinstance(value, bool):
        _validate_number_instance(value, schema, path=path)


def _validate_any_of(value: object, branches: list[object], *, path: str) -> None:
    errors: list[SchemaValidationError] = []
    for branch in branches:
        if not isinstance(branch, Mapping):
            continue
        try:
            _validate_instance(value, cast("Mapping[str, object]", branch), path=path)
        except SchemaValidationError as error:
            errors.append(error)
        else:
            return
    raise SchemaValidationError(f"{path}: value did not match anyOf ({len(errors)} branches)")


def _validate_enum(value: object, schema: Mapping[str, object], *, path: str) -> None:
    enum = schema.get("enum")
    if isinstance(enum, list) and value not in enum:
        raise SchemaValidationError(f"{path}: {value!r} is not in the closed enum")


def _validate_object_instance(
    value: Mapping[object, object], schema: Mapping[str, object], *, path: str
) -> None:
    properties = schema.get("properties")
    required = schema.get("required")
    if not isinstance(properties, Mapping) or not isinstance(required, list):
        raise SchemaValidationError(f"{path}: malformed object schema")
    missing = [key for key in required if key not in value]
    if missing:
        raise SchemaValidationError(f"{path}: missing required property {missing[0]!r}")
    extras = {str(key) for key in value if key not in properties}
    if schema.get("additionalProperties") is False and extras:
        raise SchemaValidationError(f"{path}: unexpected property {sorted(extras)[0]!r}")
    for key, child_schema in properties.items():
        if key in value and isinstance(child_schema, Mapping):
            _validate_instance(
                value[key], cast("Mapping[str, object]", child_schema), path=f"{path}.{key}"
            )


def _validate_array_instance(
    value: Sequence[object], schema: Mapping[str, object], *, path: str
) -> None:
    minimum_items = schema.get("minItems")
    maximum_items = schema.get("maxItems")
    if isinstance(minimum_items, int) and len(value) < minimum_items:
        raise SchemaValidationError(f"{path}: array has fewer than {minimum_items} items")
    if isinstance(maximum_items, int) and len(value) > maximum_items:
        raise SchemaValidationError(f"{path}: array has more than {maximum_items} items")
    item_schema = schema.get("items")
    if isinstance(item_schema, Mapping):
        for index, item in enumerate(value):
            _validate_instance(
                item,
                cast("Mapping[str, object]", item_schema),
                path=f"{path}[{index}]",
            )


def _validate_string_instance(value: str, schema: Mapping[str, object], *, path: str) -> None:
    pattern = schema.get("pattern")
    if isinstance(pattern, str) and re.fullmatch(pattern, value) is None:
        raise SchemaValidationError(f"{path}: string does not match {pattern!r}")
    _validate_format(value, schema.get("format"), path=path)


def _validate_number_instance(
    value: int | float, schema: Mapping[str, object], *, path: str
) -> None:
    minimum = schema.get("minimum")
    maximum = schema.get("maximum")
    if isinstance(minimum, int | float) and value < minimum:
        raise SchemaValidationError(f"{path}: value is below minimum {minimum}")
    if isinstance(maximum, int | float) and value > maximum:
        raise SchemaValidationError(f"{path}: value is above maximum {maximum}")


def _schema_types(value: object, *, path: str) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list) and value and all(isinstance(item, str) for item in value):
        return tuple(cast("list[str]", value))
    raise SchemaValidationError(f"{path}: schema type must be a string or non-empty string list")


def _matches_any_type(value: object, types: tuple[str, ...]) -> bool:
    return any(
        (
            (schema_type == "null" and value is None)
            or (schema_type == "object" and isinstance(value, Mapping))
            or (
                schema_type == "array"
                and isinstance(value, Sequence)
                and not isinstance(value, str | bytes)
            )
            or (schema_type == "string" and isinstance(value, str))
            or (schema_type == "integer" and isinstance(value, int) and not isinstance(value, bool))
            or (
                schema_type == "number"
                and isinstance(value, int | float)
                and not isinstance(value, bool)
            )
            or (schema_type == "boolean" and isinstance(value, bool))
        )
        for schema_type in types
    )


def _validate_format(value: str, schema_format: object, *, path: str) -> None:
    if schema_format == "uuid":
        try:
            UUID(value)
        except ValueError as error:
            raise SchemaValidationError(f"{path}: invalid uuid") from error
    elif schema_format == "date-time":
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise SchemaValidationError(f"{path}: invalid date-time") from error
