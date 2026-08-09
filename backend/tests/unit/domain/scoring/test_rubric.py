"""Buyer-owned blind-audition rubric: exact deterministic basis-point grading."""

import pytest

from procuregraph.domain.scoring.rubric import EmptyAnswerKeyError, grade_labels


@pytest.mark.parametrize(
    ("correct", "total", "expected_bp"),
    [(98, 100, 9800), (89, 100, 8900), (96, 100, 9600), (241, 250, 9640)],
)
def test_product_scores_are_derived_from_correct_over_total(
    correct: int, total: int, expected_bp: int
) -> None:
    answer_key = {f"ticket-{index}": "billing" for index in range(total)}
    predicted = {
        ticket_id: "billing" if index < correct else "bug"
        for index, ticket_id in enumerate(answer_key)
    }
    graded = grade_labels(answer_key, predicted)
    assert graded.quality.value == expected_bp
    assert graded.correct == correct
    assert graded.wrong == total - correct


def test_missing_answers_count_wrong_and_unknown_ticket_ids_do_not_add_credit() -> None:
    graded = grade_labels(
        {"expected-1": "billing", "expected-2": "bug"},
        {"expected-1": "billing", "unknown": "bug"},
    )
    assert (graded.correct, graded.total, graded.quality.value) == (1, 2, 5000)


def test_fractional_basis_points_round_half_up_using_integer_arithmetic() -> None:
    answer_key = {f"ticket-{index}": "billing" for index in range(6)}
    assert grade_labels(answer_key, {"ticket-0": "billing"}).quality.value == 1667


def test_an_empty_buyer_key_cannot_be_graded() -> None:
    with pytest.raises(EmptyAnswerKeyError, match="empty answer key"):
        grade_labels({}, {})
