from procuregraph.application.ports.records import ProcurementTask, TaskKind
from procuregraph.domain.shared.ids import TaskId
from procuregraph.infrastructure.db import task_converter
from tests.unit.infrastructure.db.conftest import mandate, offer, uid


def test_task_round_trip_with_and_without_provider() -> None:
    source = ProcurementTask(TaskId(uid(60)), mandate().id, TaskKind.AUDITION, offer().provider_id)
    assert task_converter.to_domain(task_converter.from_domain(source)) == source
    row = task_converter.from_domain(source)
    row["provider_id"] = None
    assert task_converter.to_domain(row).provider_id is None
