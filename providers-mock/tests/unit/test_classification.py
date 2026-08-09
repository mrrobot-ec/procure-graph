"""Deterministic seeded classification: stability, keyword reading, narrative pins."""

import json
from pathlib import Path

from providers_mock.classification import KEYWORDS, TicketLabel, classify, read_label
from providers_mock.provider_catalog import BUDGETFLOW, EXACTFLOW, LEGACYBATCH, ProviderSpec
from providers_mock.tickets import LABELS, Ticket, load_fixture_sets

# The expected labels live ONLY on the buyer side (blind audition: the auditor
# grades). This suite reads that canonical set to prove the mock's seeded error
# patterns realize the product-spec §4 table — it is a cross-check, not a key
# the running provider can reach.
_HIDDEN_SETS = Path(__file__).resolve().parents[3] / "backend" / "fixtures"


def _hidden(name: str) -> tuple[list[Ticket], dict[str, str]]:
    raw = json.loads((_HIDDEN_SETS / name).read_text(encoding="utf-8"))
    tickets = [Ticket(id=i["id"], text=i["text"]) for i in raw["items"]]
    answers = {i["id"]: i["expected_label"] for i in raw["items"]}
    return tickets, answers


def _correct(spec: ProviderSpec, tickets: list[Ticket], answers: dict[str, str]) -> int:
    return sum(1 for r in classify(spec, tickets) if r.label == answers[r.ticket_id])


def test_outputs_identical_across_runs():
    tickets, _ = _hidden("audition_set.json")
    for spec in (EXACTFLOW, BUDGETFLOW, LEGACYBATCH):
        assert classify(spec, tickets) == classify(spec, tickets)


def test_realized_audition_accuracy_matches_the_product_spec_table():
    """§4: ExactFlow 9800, BudgetFlow 8900 (below the 9500 floor), LegacyBatch 9600."""
    tickets, answers = _hidden("audition_set.json")
    assert len(tickets) == 100  # so bp resolution is 100, not 500
    assert _correct(EXACTFLOW, tickets, answers) == 98
    assert _correct(BUDGETFLOW, tickets, answers) == 89
    assert _correct(LEGACYBATCH, tickets, answers) == 96


def test_realized_holdout_accuracy_matches_the_verified_outcome():
    """Beat 7 quotes 96.40% on the disjoint holdout: 241 of 250."""
    tickets, answers = _hidden("holdout_set.json")
    assert len(tickets) == 250
    assert _correct(LEGACYBATCH, tickets, answers) == 241


def test_the_classifier_reads_every_shipped_sample_ticket():
    audition, holdout = load_fixture_sets()
    for item in audition.items + holdout.items:
        assert read_label(item.text) in LABELS


def test_every_keyword_reads_as_its_own_label():
    for label, keywords in KEYWORDS.items():
        for keyword in keywords:
            assert read_label(f"ticket about {keyword} please help") == label


def test_wrong_labels_stay_in_vocabulary_and_differ_from_the_reading():
    tickets, _ = _hidden("audition_set.json")
    results: list[TicketLabel] = classify(BUDGETFLOW, tickets)
    by_id = {t.id: t.text for t in tickets}
    wrong = [r for r in results if r.label != read_label(by_id[r.ticket_id])]
    assert len(wrong) == 11  # 100 - 89
    assert all(r.label in LABELS for r in wrong)


def test_unreadable_text_gets_a_stable_fallback_label():
    ticket = Ticket(id="mystery-1", text="never seen before")
    assert read_label(ticket.text) is None
    first = classify(EXACTFLOW, [ticket])
    assert first == classify(EXACTFLOW, [ticket])
    assert first[0].label in LABELS
