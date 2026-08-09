"""Deterministic seeded classifier shared by all three mock providers.

A mock provider reads the ticket text — it holds **no answer key**. The blind
audition is graded by the buyer (ProcureGraph), which is the only side that
knows the expected labels; a provider shipping the key could not be auditioned
blind at all. What ships here is a multilingual keyword table, i.e. a (crude)
classifier: it generalizes to any text carrying one of those words and knows
nothing about which tickets it will be sent.

A provider's quality (basis points) is its per-ticket probability of returning
that reading rather than a shifted one. The draw is a stable hash of (provider
seed, ticket text), so the same request always yields byte-identical outputs
across runs and processes — no RNG state, no wall clock.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from .provider_catalog import ProviderSpec
from .tickets import LABELS, Ticket

_DRAW_SPACE = 10_000  # draws are compared against quality in basis points

# One multilingual keyword table, label -> the words that read as that label.
# Longest match wins, so a longer word can refine a shorter one it contains.
KEYWORDS: Final[dict[str, tuple[str, ...]]] = {
    "account": (
        "contraseña",
        "hasło",
        "lösenord",
        "mot de passe",
        "parola",
        "password",
        "passwort",
        "senha",
        "wachtwoord",
        "пароль",
        "パスワード",
        "密码",
        "비밀번호",
    ),
    "billing": (
        "factura",
        "facture",
        "factuur",
        "faktura",
        "fattura",
        "fatura",
        "invoice",
        "rechnung",
        "счёт",
        "請求",
        "账单",
        "청구서",
    ),
    "bug": (
        "crashes",
        "falla",
        "foutmelding",
        "kraschar",
        "plante",
        "si blocca",
        "stürzt ab",
        "trava",
        "zawiesza",
        "çöküyor",
        "вылетает",
        "クラッシュ",
        "崩溃",
        "충돌",
    ),
    "refund": (
        "erstattung",
        "iade",
        "reembolso",
        "refund",
        "remboursement",
        "rimborso",
        "terugbetaling",
        "zwrot",
        "återbetalning",
        "возврат",
        "返金",
        "退款",
        "환불",
    ),
    "shipping": (
        "bezorging",
        "delivery",
        "dostawa",
        "entrega",
        "envío",
        "kargo",
        "leverans",
        "lieferung",
        "livraison",
        "spedizione",
        "доставка",
        "配送",
        "配送单",
        "배송",
    ),
}

_MATCHERS: Final[tuple[tuple[str, str], ...]] = tuple(
    sorted(
        ((keyword, label) for label, keywords in KEYWORDS.items() for keyword in keywords),
        key=lambda pair: (-len(pair[0]), pair[0]),
    )
)


@dataclass(frozen=True)
class TicketLabel:
    """One classified ticket: the provider's answer for a submitted item."""

    ticket_id: str
    label: str


def read_label(text: str) -> str | None:
    """The provider's own reading of the text, or None when nothing matches."""
    lowered = text.lower()
    for keyword, label in _MATCHERS:
        if keyword in lowered:
            return label
    return None


def _draw(seed: str, text: str) -> int:
    digest = hashlib.sha256(f"{seed}:{text}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % _DRAW_SPACE


def _shifted(label: str) -> str:
    return LABELS[(LABELS.index(label) + 1) % len(LABELS)]


def classify(spec: ProviderSpec, tickets: Sequence[Ticket]) -> list[TicketLabel]:
    """Label tickets at the provider's seeded quality; unreadable text gets a stable guess."""
    results: list[TicketLabel] = []
    for ticket in tickets:
        read = read_label(ticket.text)
        draw = _draw(spec.seed, ticket.text)
        if read is None:
            label = LABELS[draw % len(LABELS)]
        elif draw < spec.quality_bp:
            label = read
        else:
            label = _shifted(read)
        results.append(TicketLabel(ticket_id=ticket.id, label=label))
    return results
