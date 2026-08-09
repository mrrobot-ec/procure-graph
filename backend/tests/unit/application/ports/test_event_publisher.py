"""EventPublisher: a recording fake satisfies the protocol."""

from procuregraph.application.ports.event_publisher import EventPublisher
from procuregraph.domain.agents.events import AgentFrozen
from tests.unit.application.conftest import AGENT
from tests.unit.application.fakes import RecordingPublisher


async def test_a_recording_publisher_satisfies_the_protocol() -> None:
    publisher: EventPublisher = RecordingPublisher()
    event = AgentFrozen(AGENT)
    await publisher.publish((event,))
    assert isinstance(publisher, RecordingPublisher)
    assert publisher.published == [event]
