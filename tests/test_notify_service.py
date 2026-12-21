import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Self
from urllib.parse import parse_qs

import aiomqtt
import httpx
import pytest
from structlog.testing import capture_logs

from home_platform.bus.__main__ import build_parser
from home_platform.bus.contracts import (
    Notification,
    ServiceState,
    Severity,
    SystemStatus,
    service_status,
    telegram_notification,
)
from home_platform.bus.memory import MemoryBus
from home_platform.bus.mqtt import MqttBus, probe_identifier, read_identifier
from home_platform.bus.settings import BrokerSettings
from home_platform.bus.topics import decode, encode
from home_platform.metrics.forecast import SERVICE as METRICS
from home_platform.metrics.sampler import SERVICE as SAMPLER
from home_platform.notify.__main__ import run
from home_platform.notify.port import ChannelName, NotifyError, Unanswered
from home_platform.notify.publisher import BusNotifier
from home_platform.notify.service import NotifierService
from home_platform.notify.settings import SERVICE, NotifierSettings
from home_platform.notify.telegram import TelegramChannel
from home_platform.presence import offline_will
from home_platform.registry import ALERTERS
from home_platform.sentinel.watch import SERVICE as SENTINEL
from home_platform.ui.server import SERVICE as UI
from home_platform.updates.state import SERVICE as UPDATES

AT = datetime(2026, 9, 1, 6, 45, tzinfo=UTC)
QUICK = BrokerSettings(identifier=SERVICE, connect_timeout_seconds=0.05, reconnect_min_seconds=0.01)


class QueueingBroker:
    def __init__(self, *queued: aiomqtt.Message) -> None:
        self.options: dict[str, object] = {}
        self._queued = list(queued)

    def __call__(self, **options: object) -> Self:
        self.options = options
        return self

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    async def subscribe(self, *_: object, **__: object) -> None: ...

    async def publish(self, *_: object, **__: object) -> None: ...

    @property
    def messages(self) -> AsyncIterator[aiomqtt.Message]:
        return self

    def __aiter__(self) -> Self:
        return self

    async def __anext__(self) -> aiomqtt.Message:
        if self._queued:
            return self._queued.pop(0)
        await asyncio.sleep(3600)
        raise StopAsyncIteration


class RefusingBroker(QueueingBroker):
    async def __aenter__(self) -> Self:
        raise aiomqtt.MqttCodeError(135, "Not authorized")


class FakeChannel:
    def __init__(self, failure: str | None = None) -> None:
        self.failure = failure
        self.delivered: list[tuple[str, Notification, datetime]] = []

    @property
    def name(self) -> ChannelName:
        return ChannelName.TELEGRAM

    async def send(self, service: str, notification: Notification, delivered: datetime) -> None:
        if self.failure is not None:
            raise NotifyError(self.failure)
        self.delivered.append((service, notification, delivered))

    async def answered(self) -> Unanswered | None:
        return None

    async def close(self) -> None: ...


def alert() -> Notification:
    return Notification(
        severity=Severity.CRITICAL,
        title="readiness timed out",
        body="no READY=1 before the timeout",
        at=AT,
    )


def sender(handler: object) -> TelegramChannel:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    settings = NotifierSettings(bot_token="token", chat_id=1, retry_backoff_seconds=0.001)
    return TelegramChannel(settings, httpx.AsyncClient(transport=transport))


async def serving(bus: MemoryBus, telegram: TelegramChannel, delivered: datetime = AT) -> None:
    service = NotifierService(bus, (telegram,), lambda: delivered)
    await service.listen()
    await service.start()


async def test_a_published_alert_reaches_telegram() -> None:
    sent: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await serving(bus, sender(handler))
    await BusNotifier(bus, "metrics").notify(alert())

    assert len(sent) == 1
    assert b"readiness+timed+out" in sent[0]


async def test_a_delivered_alert_is_logged_with_its_sender_and_title_only() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await serving(bus, sender(handler))
    with capture_logs() as logs:
        await bus.publish(telegram_notification("metrics"), alert())

    [line] = [line for line in logs if line["event"] == "the alert was delivered"]
    assert line == {
        "event": "the alert was delivered",
        "log_level": "info",
        "service": "metrics",
        "title": "readiness timed out",
    }


async def test_an_alert_is_formatted_with_the_sender_its_topic_names() -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(parse_qs(request.content.decode())["text"][0])
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await serving(bus, sender(handler))
    await bus.publish(telegram_notification("metrics"), alert())

    assert len(sent) == 1
    assert f"<i>metrics · {AT.astimezone():%H:%M}</i>" in sent[0]


async def test_an_alert_delivered_a_day_late_names_the_day_it_was_raised() -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(parse_qs(request.content.decode())["text"][0])
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await serving(bus, sender(handler), AT + timedelta(days=1))
    await bus.publish(telegram_notification("metrics"), alert())

    assert f"<i>metrics · {AT.astimezone():%Y-%m-%d %H:%M}</i>" in sent[0]


async def test_an_alert_from_a_sender_the_registry_does_not_name_is_dropped() -> None:
    sent: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await serving(bus, sender(handler))
    with capture_logs() as logs:
        await bus.publish(telegram_notification("intruder"), alert())

    assert sent == []
    assert [(entry["event"], entry["service"]) for entry in logs] == [
        ("an alert from an unknown sender was dropped", "intruder")
    ]


async def test_an_alert_reaches_any_channel_the_port_describes() -> None:
    channel = FakeChannel()
    bus = MemoryBus()
    service = NotifierService(bus, (channel,), lambda: AT)
    await service.listen()

    await BusNotifier(bus, "metrics").notify(alert())

    assert channel.delivered == [("metrics", alert(), AT)]


async def test_a_channel_that_raises_is_logged_and_the_notifier_carries_on() -> None:
    channel = FakeChannel(failure="refused")
    bus = MemoryBus()
    service = NotifierService(bus, (channel,), lambda: AT)
    await service.listen()

    with capture_logs() as logs:
        await BusNotifier(bus, "metrics").notify(alert())

    [line] = logs
    assert line["event"] == "the alert could not be delivered"
    assert line["error"] == "refused"


def test_every_unit_that_writes_alerts_is_a_known_sender() -> None:
    assert {UI, SENTINEL, METRICS, UPDATES} == ALERTERS


async def test_the_notifier_announces_itself_as_online() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await serving(bus, sender(handler))

    assert bus.delivered[0].path == "home/system/notifier/status"
    assert bus.delivered[0].retain is True
    status = decode(SystemStatus, bus.delivered[0].payload)
    assert status.state is ServiceState.ONLINE


async def test_a_failing_send_does_not_reach_the_publisher() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="rejected")

    bus = MemoryBus()
    await serving(bus, sender(handler))
    with capture_logs() as logs:
        await BusNotifier(bus, "metrics").notify(alert())

    assert [entry["event"] for entry in logs] == ["the alert could not be delivered"]


async def test_the_publisher_never_chooses_the_destination() -> None:
    bus = MemoryBus()
    await BusNotifier(bus, "platform-ui").notify(alert())

    assert bus.delivered[0].path == "home/notify/platform-ui/telegram"
    assert b"chat_id" not in bus.delivered[0].payload


async def test_the_will_marks_the_service_offline_on_its_own_status_topic() -> None:
    will = offline_will("notifier")

    assert will.topic == service_status("notifier")
    assert will.topic.retain is True
    assert will.payload.state is ServiceState.OFFLINE


async def test_an_alert_queued_while_the_notifier_was_away_reaches_telegram_on_connect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[bytes] = []
    arrived = asyncio.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        arrived.set()
        return httpx.Response(200, json={"ok": True})

    path = telegram_notification(SAMPLER).path
    broker = QueueingBroker(aiomqtt.Message(path, encode(alert()), 1, False, 1, None))
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    bus = MqttBus(QUICK, persistent=True)
    await NotifierService(bus, (sender(handler),)).listen()
    await bus.start()
    async with asyncio.timeout(1):
        await arrived.wait()
    await bus.stop()

    assert broker.options["clean_session"] is False
    assert len(sent) == 1
    assert b"readiness+timed+out" in sent[0]


async def test_the_notifier_connects_with_a_session_the_broker_keeps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broker = RefusingBroker()
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)

    assert await run(QUICK, NotifierSettings(bot_token="not-a-token", chat_id=1)) == 1
    assert broker.options["clean_session"] is False
    assert broker.options["identifier"] == SERVICE


async def test_every_other_bus_connects_with_a_clean_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broker = QueueingBroker()
    monkeypatch.setattr("home_platform.bus.mqtt.aiomqtt.Client", broker)
    bus = MqttBus(QUICK.model_copy(update={"identifier": SAMPLER}))
    await bus.start()
    await bus.stop()

    assert broker.options["clean_session"] is True


def test_no_other_client_connects_under_the_notifier_session() -> None:
    probe = build_parser().parse_args(["check-broker"]).command
    others = {
        UI,
        SENTINEL,
        SAMPLER,
        UPDATES,
        probe,
        probe_identifier(probe, anonymous=True),
        read_identifier(probe),
    }

    assert SERVICE not in others
