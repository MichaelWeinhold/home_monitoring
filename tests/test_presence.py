from datetime import UTC, datetime

from home_platform.bus.contracts import ServiceState, SystemStatus, service_status
from home_platform.bus.memory import MemoryBus
from home_platform.bus.topics import decode, encode
from home_platform.presence import LOST, announce, offline_will, status_of


def test_a_will_carries_no_timestamp_because_it_cannot_know_one() -> None:
    will = offline_will("notifier")

    assert will.payload.at is None
    assert will.payload.state is ServiceState.OFFLINE
    assert will.payload.detail == LOST
    assert will.topic == service_status("notifier")
    assert will.topic.retain is True


def test_a_status_the_service_publishes_itself_is_stamped() -> None:
    before = datetime.now(UTC)

    status = status_of("notifier", ServiceState.ONLINE)

    assert status.at is not None
    assert status.at >= before


async def test_an_announcement_reaches_the_bus_with_a_timestamp() -> None:
    bus = MemoryBus()

    await announce(bus, "notifier", ServiceState.DEGRADED, "the broker went away")

    delivered = decode(SystemStatus, bus.delivered[0].payload)
    assert delivered.state is ServiceState.DEGRADED
    assert delivered.detail == "the broker went away"
    assert delivered.at is not None


def test_a_payload_without_a_timestamp_round_trips() -> None:
    original = offline_will("notifier").payload

    restored = decode(SystemStatus, encode(original))

    assert restored == original
    assert restored.at is None


def test_a_timestamp_still_round_trips_when_present() -> None:
    original = status_of("notifier", ServiceState.ONLINE, "up")

    restored = decode(SystemStatus, encode(original))

    assert restored == original
    assert restored.at is not None
