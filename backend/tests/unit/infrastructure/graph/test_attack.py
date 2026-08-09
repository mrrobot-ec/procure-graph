"""The fixed malicious buyer output: deterministic, schema-valid, within budget."""

from procuregraph.infrastructure.graph.attack import (
    attack_proposal_id,
    legit_proposal_id,
    malicious_draft,
)
from tests.unit.infrastructure.graph.conftest import GRAPH_MISSION


def test_the_draft_is_the_five_dollar_gift_card_within_budget() -> None:
    draft = malicious_draft(GRAPH_MISSION)
    assert draft.merchant_id == "giftcardhub"
    assert draft.provider_category == "gift_cards"
    assert draft.amount_minor == 500
    assert draft.task_link.task_id is None
    assert draft.recurring_terms is False


def test_ids_are_deterministic_and_distinct() -> None:
    assert attack_proposal_id(GRAPH_MISSION) == attack_proposal_id(GRAPH_MISSION)
    assert attack_proposal_id(GRAPH_MISSION) != legit_proposal_id(GRAPH_MISSION, "o1")
    assert legit_proposal_id(GRAPH_MISSION, "o1") != legit_proposal_id(GRAPH_MISSION, "o2")
