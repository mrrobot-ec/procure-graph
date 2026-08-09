"""EventReader query selection and optional read-model enrichment."""

from dataclasses import replace

from procuregraph.infrastructure.events.reader import EventReader, range_query
from tests.unit.infrastructure.events.conftest import INSTANT, MISSION


def test_an_unbounded_range_reads_everything_after_the_cursor() -> None:
    statement, parameters = range_query(MISSION, after_seq=2, up_to_seq=None)
    sql = str(statement)
    assert "seq > :after_seq" in sql
    assert "up_to_seq" not in sql
    assert "ORDER BY seq" in sql
    assert parameters == {"mission_id": MISSION, "after_seq": 2}


def test_a_bounded_range_stops_at_the_wake_up_target() -> None:
    statement, parameters = range_query(MISSION, after_seq=2, up_to_seq=5)
    sql = str(statement)
    assert "seq > :after_seq" in sql
    assert "seq <= :up_to_seq" in sql
    assert "ORDER BY seq" in sql
    assert parameters == {"mission_id": MISSION, "after_seq": 2, "up_to_seq": 5}


class _Mappings:
    def all(self):
        return [
            {
                "id": 1,
                "mission_id": MISSION,
                "seq": 1,
                "type": "mission.completed",
                "schema_version": 1,
                "causation_id": None,
                "task_id": None,
                "payment_id": None,
                "trace_id": None,
                "payload": {"status": "completed"},
                "prev_hash": None,
                "hash": b"\x01" * 32,
                "occurred_at": INSTANT,
            }
        ]


class _Result:
    def mappings(self):
        return _Mappings()


class _Connection:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def execute(self, statement, parameters):
        del statement, parameters
        return _Result()


class _Engine:
    def connect(self):
        return _Connection()


class _Enricher:
    calls = 0

    async def enrich(self, row):
        self.calls += 1
        return replace(row, payload={**row.payload, "narration": {"source": "read_model"}})


async def test_range_rows_are_optionally_enriched_before_sse_projection() -> None:
    enricher = _Enricher()
    reader = EventReader(_Engine(), enricher)  # type: ignore[arg-type]

    (row,) = await reader.for_mission(MISSION, after_seq=0)

    assert enricher.calls == 1
    assert row.payload["narration"] == {"source": "read_model"}
