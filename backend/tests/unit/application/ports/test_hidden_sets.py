"""HiddenSetPort vocabulary stays answer-keyed only on the buyer side."""

from procuregraph.application.ports.hidden_sets import HiddenTicket


def test_hidden_ticket_exposes_input_without_an_expected_label() -> None:
    ticket = HiddenTicket(id="aud-00001", text="Cannot sign in after reset")

    assert ticket.id == "aud-00001"
    assert ticket.text == "Cannot sign in after reset"
    assert not hasattr(ticket, "expected_label")
