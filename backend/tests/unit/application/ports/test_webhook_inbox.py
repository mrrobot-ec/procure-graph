"""Webhook inbox DTOs expose the four exhaustive claim outcomes."""

from procuregraph.application.ports.webhook_inbox import InboxClaim, InboxDisposition


def test_claim_dispositions_are_stable_lowercase_values() -> None:
    assert [item.value for item in InboxDisposition] == [
        "accepted",
        "reprocess",
        "duplicate",
        "hash_mismatch",
    ]
    assert InboxClaim(InboxDisposition.DUPLICATE, "hash").existing_hash == "hash"
