"""TaskLinked: a purchase must be anchored to the scorer-selected purchase task."""

from uuid import UUID

from procuregraph.domain.policy.rules.task_linked import TASK_LINK_MISSING, evaluate
from procuregraph.domain.policy.verdict import Severity
from procuregraph.domain.shared.ids import TaskId
from tests.unit.domain.policy.conftest import make_context


def test_a_purchase_linked_to_the_selected_task_passes() -> None:
    assert evaluate(make_context()).passed


def test_a_missing_task_link_is_unanchored_spending() -> None:
    result = evaluate(make_context(proposal_task_id=None))
    assert result.reasons == (TASK_LINK_MISSING,)
    assert result.severity is Severity.SECURITY


def test_no_selected_purchase_task_also_means_no_link() -> None:
    result = evaluate(make_context(purchase_task_id=None))
    assert result.reasons == (TASK_LINK_MISSING,)


def test_a_link_to_a_different_task_is_no_link() -> None:
    result = evaluate(make_context(proposal_task_id=TaskId(UUID(int=0x99))))
    assert result.reasons == (TASK_LINK_MISSING,)
