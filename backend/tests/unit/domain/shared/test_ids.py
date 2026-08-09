"""Identifier NewTypes preserve their underlying values."""

from uuid import UUID

from procuregraph.domain.shared.ids import MissionId, ProviderId

UUID_A = UUID("00000000-0000-0000-0000-00000000000a")


def test_uuid_ids_wrap_uuids() -> None:
    assert MissionId(UUID_A) == UUID_A


def test_provider_id_wraps_strings() -> None:
    assert ProviderId("legacybatch") == "legacybatch"
