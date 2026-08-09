"""MissionEventHub: per-mission fan-out with subscriber isolation."""

from procuregraph.infrastructure.events.hub import MissionEventHub
from procuregraph.infrastructure.events.projections import PublicEvent

MISSION_A = "00000000-0000-0000-0000-0000000000a1"
MISSION_B = "00000000-0000-0000-0000-0000000000b2"


def event(seq: int) -> PublicEvent:
    return PublicEvent(seq=seq, body={"seq": seq})


async def test_every_subscriber_of_a_mission_receives_each_event() -> None:
    hub = MissionEventHub()
    first = hub.subscribe(MISSION_A)
    second = hub.subscribe(MISSION_A)
    hub.publish(MISSION_A, event(1))
    assert (await first.get()).seq == 1
    assert (await second.get()).seq == 1


async def test_missions_are_isolated_from_each_other() -> None:
    hub = MissionEventHub()
    watcher_a = hub.subscribe(MISSION_A)
    watcher_b = hub.subscribe(MISSION_B)
    hub.publish(MISSION_A, event(1))
    hub.publish(MISSION_B, event(9))
    assert (await watcher_a.get()).seq == 1
    assert (await watcher_b.get()).seq == 9
    assert watcher_a.queue.empty()
    assert watcher_b.queue.empty()


def test_publishing_with_no_subscribers_is_a_no_op() -> None:
    MissionEventHub().publish(MISSION_A, event(1))


async def test_a_closed_subscription_stops_receiving() -> None:
    hub = MissionEventHub()
    kept = hub.subscribe(MISSION_A)
    dropped = hub.subscribe(MISSION_A)
    dropped.close()
    hub.publish(MISSION_A, event(1))
    assert (await kept.get()).seq == 1
    assert dropped.queue.empty()
    assert hub.subscriber_count(MISSION_A) == 1


def test_closing_the_last_subscription_forgets_the_mission() -> None:
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION_A)
    subscription.close()
    assert hub.subscriber_count(MISSION_A) == 0


def test_closing_twice_is_harmless() -> None:
    hub = MissionEventHub()
    subscription = hub.subscribe(MISSION_A)
    subscription.close()
    subscription.close()
    assert hub.subscriber_count(MISSION_A) == 0
