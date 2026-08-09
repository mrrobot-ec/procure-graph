from datetime import timedelta

from procuregraph.domain.payment.card_scope import CardScope
from procuregraph.domain.payment.credential import Credential
from procuregraph.domain.shared.ids import CredentialId
from procuregraph.domain.shared.money import Money
from procuregraph.infrastructure.db import credential_converter
from tests.unit.infrastructure.db.conftest import NOW, proposal, uid


def test_credential_round_trip_and_expired_window_floor() -> None:
    source = Credential(
        id=CredentialId(uid(41)),
        proposal_id=proposal().id,
        scope=CardScope("merchant-a", Money(1_800, "USD"), 20),
    )
    row = credential_converter.from_domain(source, NOW)
    restored = credential_converter.to_domain(row, NOW)
    assert restored == source
    assert restored.scope == source.scope
    row["expires_at"] = NOW - timedelta(minutes=2)
    assert credential_converter.to_domain(row, NOW).scope.expires_after_minutes == 1
