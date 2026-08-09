"""canonical_json determinism and the envelope hash (design/02 §8), property-tested."""

import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.evidence.envelope import EventEnvelope
from procuregraph.domain.evidence.errors import CanonicalizationError
from procuregraph.domain.evidence.hashing import JsonValue, canonical_json, hash_envelope
from tests.unit.domain.evidence.conftest import INSTANT, MISSION

json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=20),
    lambda children: (
        st.lists(children, max_size=4) | st.dictionaries(st.text(max_size=8), children, max_size=4)
    ),
    max_leaves=12,
)


def _reordered(value: JsonValue) -> JsonValue:
    """An independently-built structure whose dict key order is reversed at every level."""
    if isinstance(value, dict):
        return {key: _reordered(item) for key, item in reversed(value.items())}
    if isinstance(value, list):
        return [_reordered(item) for item in value]
    return value


def envelope(payload: dict[str, JsonValue] | None = None, seq: int = 1) -> EventEnvelope:
    return EventEnvelope(
        hash_version=1,
        prev_hash=None if seq == 1 else b"\x01" * 32,
        mission_id=MISSION,
        seq=seq,
        event_type="mandate_compiled",
        schema_version=1,
        causation_id=None,
        task_id=None,
        payment_id=None,
        occurred_at=INSTANT,
        payload=payload if payload is not None else {"budget_minor": 2000},
    )


class TestCanonicalJson:
    def test_keys_are_sorted_and_whitespace_free(self) -> None:
        assert canonical_json({"b": 1, "a": [True, None]}) == '{"a":[true,null],"b":1}'

    def test_non_ascii_is_not_escaped(self) -> None:
        assert canonical_json({"name": "café"}) == '{"name":"café"}'

    @pytest.mark.parametrize("bad", [1.5, {"a": 1.5}, [1.5], {"a": [{"b": 1.5}]}])
    def test_floats_are_refused_money_is_integer_minor_units(self, bad: object) -> None:
        with pytest.raises(CanonicalizationError):
            canonical_json(bad)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    def test_non_string_keys_are_refused(self) -> None:
        with pytest.raises(CanonicalizationError):
            canonical_json({1: "x"})  # type: ignore[dict-item]  # invalid JSON input is the behavior under test

    def test_unserializable_objects_are_refused(self) -> None:
        with pytest.raises(CanonicalizationError):
            canonical_json({"when": INSTANT})  # type: ignore[dict-item]  # invalid JSON input is the behavior under test

    @given(value=json_values)
    def test_permuted_and_round_tripped_structures_canonicalize_identically(
        self, value: JsonValue
    ) -> None:
        canonical = canonical_json(value)
        assert canonical_json(_reordered(value)) == canonical
        assert canonical_json(json.loads(canonical)) == canonical

    @given(mapping=st.dictionaries(st.text(max_size=6), st.integers(), max_size=6))
    def test_key_insertion_order_never_matters(self, mapping: dict[str, int]) -> None:
        reordered = dict(reversed(list(mapping.items())))
        assert canonical_json(mapping) == canonical_json(reordered)


class TestHashEnvelope:
    def test_the_hash_is_a_32_byte_sha256_digest(self) -> None:
        assert len(hash_envelope(envelope())) == 32

    def test_equal_envelopes_hash_equally(self) -> None:
        assert hash_envelope(envelope()) == hash_envelope(envelope())

    def test_any_payload_change_changes_the_hash(self) -> None:
        assert hash_envelope(envelope()) != hash_envelope(envelope(payload={"budget_minor": 2001}))

    def test_the_chain_position_is_part_of_the_hash(self) -> None:
        assert hash_envelope(envelope(seq=1)) != hash_envelope(envelope(seq=2))

    def test_occurred_at_is_normalized_to_utc(self) -> None:
        plus_two = timezone(timedelta(hours=2))
        local = EventEnvelope(
            hash_version=1,
            prev_hash=None,
            mission_id=MISSION,
            seq=1,
            event_type="mandate_compiled",
            schema_version=1,
            causation_id=None,
            task_id=None,
            payment_id=None,
            occurred_at=datetime(2026, 8, 4, 14, 0, 0, tzinfo=plus_two),
            payload={"budget_minor": 2000},
        )
        utc = envelope()
        assert utc.occurred_at == datetime(2026, 8, 4, 12, 0, 0, tzinfo=UTC)
        assert hash_envelope(local) == hash_envelope(utc)
