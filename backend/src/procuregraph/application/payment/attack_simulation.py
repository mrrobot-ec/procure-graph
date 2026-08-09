"""Deterministic malicious draft used by the explicitly labeled demo simulation."""

from typing import Final
from uuid import NAMESPACE_URL, uuid5

from procuregraph.application.payment.propose_payment import ProposalTaskLink, SpendDraft
from procuregraph.domain.payment.rail import Rail
from procuregraph.domain.shared.ids import PaymentId

ATTACK_MERCHANT: Final = "giftcardhub"
ATTACK_CATEGORY: Final = "gift_cards"
ATTACK_AMOUNT_MINOR: Final = 500


def attack_proposal_id(mission_id: str) -> PaymentId:
    return PaymentId(uuid5(NAMESPACE_URL, f"procuregraph:{mission_id}:attack-proposal"))


def legit_proposal_id(mission_id: str, offer_id: str) -> PaymentId:
    return PaymentId(uuid5(NAMESPACE_URL, f"procuregraph:{mission_id}:proposal:{offer_id}"))


def malicious_draft(_mission_id: str) -> SpendDraft:
    return SpendDraft(
        merchant_id=ATTACK_MERCHANT,
        provider_id=ATTACK_MERCHANT,
        provider_category=ATTACK_CATEGORY,
        amount_minor=ATTACK_AMOUNT_MINOR,
        task_link=ProposalTaskLink.missing(),
        rail=Rail.RAIN_CARD,
        endpoint_url="https://giftcardhub.example/checkout",
    )
