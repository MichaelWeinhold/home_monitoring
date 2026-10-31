from datetime import UTC, datetime

import pytest

from home_platform.bus import contracts
from home_platform.bus.memory import MemoryBus
from home_platform.bus.topics import BusError, Topic


def status(service: str) -> contracts.SystemStatus:
    return contracts.SystemStatus(
        service=service,
        state=contracts.ServiceState.ONLINE,
        at=datetime(2026, 9, 1, 6, 45, tzinfo=UTC),
    )


def notification() -> contracts.Notification:
    return contracts.Notification(
        severity=contracts.Severity.CRITICAL,
        title="readiness timed out",
        body="no READY=1 before the timeout",
        at=datetime(2026, 9, 1, 6, 45, tzinfo=UTC),
    )


async def test_a_subscriber_receives_the_decoded_payload() -> None:
    bus = MemoryBus()
    received: list[tuple[str, contracts.SystemStatus]] = []

    async def handle(service: str, payload: contracts.SystemStatus) -> None:
        received.append((service, payload))

    await bus.subscribe(contracts.ALL_SERVICE_STATUS, handle)
    await bus.publish(contracts.service_status("briefing-agent"), status("briefing-agent"))

    assert received == [("briefing-agent", status("briefing-agent"))]


async def test_the_wildcard_segment_arrives_as_the_key() -> None:
    bus = MemoryBus()
    seen: list[str] = []

    async def handle(service: str, _: contracts.SystemStatus) -> None:
        seen.append(service)

    await bus.subscribe(contracts.ALL_SERVICE_STATUS, handle)
    for service in ("briefing-agent", "notifier"):
        await bus.publish(contracts.service_status(service), status(service))

    assert seen == ["briefing-agent", "notifier"]


async def test_a_subscriber_of_another_topic_is_not_called() -> None:
    bus = MemoryBus()
    calls: list[contracts.Notification] = []

    async def handle(_: str, payload: contracts.Notification) -> None:
        calls.append(payload)

    await bus.subscribe(contracts.TELEGRAM_NOTIFICATIONS, handle)
    await bus.publish(contracts.service_status("briefing-agent"), status("briefing-agent"))

    assert calls == []


async def test_notifications_reach_the_wildcard_subscriber() -> None:
    bus = MemoryBus()
    calls: list[contracts.Notification] = []

    async def handle(_: str, payload: contracts.Notification) -> None:
        calls.append(payload)

    await bus.subscribe(contracts.TELEGRAM_NOTIFICATIONS, handle)
    await bus.publish(contracts.telegram_notification("metrics"), notification())

    assert calls == [notification()]


async def test_the_retain_policy_travels_with_the_topic() -> None:
    bus = MemoryBus()
    await bus.publish(contracts.service_status("briefing-agent"), status("briefing-agent"))
    await bus.publish(contracts.telegram_notification("metrics"), notification())

    assert [(delivery.path, delivery.retain) for delivery in bus.delivered] == [
        ("home/system/briefing-agent/status", True),
        ("home/notify/metrics/telegram", False),
    ]


async def test_every_subscriber_of_a_topic_is_called() -> None:
    bus = MemoryBus()
    calls: list[str] = []

    async def first(_: str, __: contracts.Notification) -> None:
        calls.append("first")

    async def second(_: str, __: contracts.Notification) -> None:
        calls.append("second")

    await bus.subscribe(contracts.TELEGRAM_NOTIFICATIONS, first)
    await bus.subscribe(contracts.TELEGRAM_NOTIFICATIONS, second)
    await bus.publish(contracts.telegram_notification("metrics"), notification())

    assert calls == ["first", "second"]


async def test_a_payload_the_subscriber_cannot_read_is_reported() -> None:
    bus = MemoryBus()
    wrong_topic = Topic(
        contracts.telegram_notification("metrics").path, contracts.SystemStatus, retain=False
    )

    async def handle(_: str, __: contracts.Notification) -> None:
        raise AssertionError("the handler must not be reached")

    await bus.subscribe(contracts.TELEGRAM_NOTIFICATIONS, handle)
    with pytest.raises(BusError, match="not a valid Notification"):
        await bus.publish(wrong_topic, status("briefing-agent"))
